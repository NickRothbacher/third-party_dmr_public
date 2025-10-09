##############################################################################
# Constructs the DMR matrix and updates the DMR accounting file for a given
# state.
#
# This script:
#   - creates a function to construct the DMR matrix for the state by
#       - cleaning variable names and filtering out DMRs w/o enough nonzero vals.
#         & w/o enough measured parameters (the filters EPA was using?),
#       - filtering duplicates and permits that are "allowed" to duplicate
#         (i.e., KY coal mines: KYGW4 and KYGE4),
#       - converting binary parameters to NA (so they're not considered),
#       - randomly dropping duplicated parameters (at the DMR level),
#       - and concatenating parameter names and parameter values;
#   - constructs the DMR matrix;
#   - and updates the DMR accounting file.
# We keep only those DMRs that we can uniquely define with our DMR ID variables
# (see 1_1 for details on how we uniquely ID DMRs).
#
# Inputs:
#   - data/permit_details.csv
#   - processed/repeated_dmr_test/<state>/<state>_values_for_full_repeated_dmr_test.csv
#   - processed/repeated_dmr_test/<state>/<state>_dmrs_accounting.csv
#
# Outputs:
#   - processed/repeated_dmr_test/<state>/<state>_dmr_matrix.csv
#
# Updates:
#   - processed/repeated_dmr_test/<state>/<state>_dmrs_accounting.csv
#
# Author(s): Vicente Guerra, Nic Rothbacher
#
# TO DO:
#   - Check for any additional configuration parameters that could be set in
#     'config.yml'.
#   - Do we need 'identification source' column?
#
################################################################################

# 0) Set-up. -------------------------------------------------------------------

# set max of variables
.Machine$integer.max = 10000000000000
# turn off scientific notation
options(scipen = 999)


# 1) Create function to construct the DMR matrix. ------------------------------
print(paste0("Step 1_2.1 for ", state, "."))

create_dmr_submission_matrix <-
  function(dmrs, min_values, min_detects, min_parameters) {
    
 	print(paste0("step 1.1 in 1_2 ",state))     
      # 1.1) Clean variable names & filter out DMRs without enough nonzero values. -
      dmr_submission_matrix1 <- dmrs %>%
        # distinguish variables constructed by us (lowercase)
        dplyr::rename_all(.funs = toupper) %>%
        dplyr::rename(nondetect = NONDETECT,
                      submission_origin = SUBMISSION_ORIGIN,
                      lab_name = LAB_NAME,
                      identification_source = IDENTIFICATION_SOURCE,
                      dmr_submission_id = DMR_SUBMISSION_ID,
                      parameter_id = PARAMETER_ID) %>%
        # clean lab names and limit set variable
        mutate(
          NPDES_PERMIT_ID = str_trim(NPDES_PERMIT_ID),
          lab_name = str_trim(lab_name)
        ) 
	print(paste0("step 1.1.1 in 1_2 ",state))
	print(paste0("Before: ",dim(dmr_submission_matrix1)))
      dmr_submission_matrix12 <- dmr_submission_matrix1 %>%
        # filter out the DMR submissions without enough nonzero values
        group_by(dmr_submission_id) %>% 
        filter(
          sum(!is.na(DMR_VALUE_NMBR) & DMR_VALUE_NMBR > 0) >= min_values &
            sum(!is.na(DMR_VALUE_NMBR) & DMR_VALUE_NMBR > 0 & !nondetect & GINI_INDEX <= gini_thres & NUM_DISTINCT_VALUES > num_unique_thres, na.rm=T) >= min_detects
            ) %>%
            ungroup()
       print(paste0("After filtering: ",dim(dmr_submission_matrix12)))

    	print(paste0("step 1.1.2 ",state))
       dmr_submission_matrix13 <- dmr_submission_matrix12 %>%
            #Here we only keep the ones where nondetects are False(so any we keep need to be false)
            # We stopped doing this because we expanded our definition of nondetect
            #select(-nondetect) %>%
            mutate(
              DMR_VALUE_NMBR = ifelse(nondetect, "*", DMR_VALUE_NMBR)
              )%>%
            mutate (
              DMR_VALUE_NMBR = ifelse(DMR_VALUE_NMBR <= 0, "*", DMR_VALUE_NMBR)
            )%>%
            #this doesn't work because if gini or num distinct are NA this resolves to NA. How can they be NA?
            mutate(
              DMR_VALUE_NMBR = ifelse(GINI_INDEX > gini_thres | NUM_DISTINCT_VALUES <= num_unique_thres, "*", DMR_VALUE_NMBR)
            )%>%
            # drop trailing zeros from parameter values (e.g., change 0.100 to 0.1)
            mutate(
              DMR_VALUE_NMBR = prettyNum(as.numeric(DMR_VALUE_NMBR), drop0trailing = TRUE)) %>%
            mutate(
              # set required parameters that are missing to be "*"
              DMR_VALUE_NMBR = ifelse(str_detect(DMR_VALUE_NMBR, "NA"), "*", DMR_VALUE_NMBR)
            )
          
	   print(paste0("Step 1.2 in 1_2 ",state))
          # 1.2) Filter out duplicates & permits that are "allowed" to duplicate DMRs. -
          dmr_submission_matrix2 <- dmr_submission_matrix13 %>%
            # remove any rows that are non-unique, in which case we don't need them
            distinct() %>%
            # remove permits that are "allowed" to duplicate
            filter(!str_detect(NPDES_PERMIT_ID, "KYGW4")) %>%
            filter(!str_detect(NPDES_PERMIT_ID, "KYGE4"))
          #[1] 1488   22
          print(paste0("Step 1.3 in 1_2 ",state))
          # 1.3) Remove binary parameters from consideration. --------------------------
          dmr_submission_matrix3 <- dmr_submission_matrix2 %>%
            group_by(parameter_id) %>%
            #mutate(n_diff_param_values = n_distinct(as.numeric(DMR_VALUE_NMBR))) %>%
            mutate(DMR_VALUE_NMBR = ifelse(NUM_DISTINCT_VALUES <= 2,
                                           "*", DMR_VALUE_NMBR)) %>%
            #select(-n_diff_param_values) %>%
            ungroup()
          print(paste0("Step 1.4 in 1_2 ",state))
          # 1.4) Randomly drop repeated parameters (at the DMR level). -----------------
          dmr_submission_matrix4 <- dmr_submission_matrix3 %>%
            # shuffle data to keep a random parameter whenever they're duplicated
            slice_sample(prop = 1) %>%
            group_by(dmr_submission_id, parameter_id) %>%
            # whenever a parameter is duplicated, don't consider ones with NA values (*)
            arrange(str_detect(DMR_VALUE_NMBR, "\\*"), .by_group = TRUE) %>%
            distinct(
              NPDES_PERMIT_ID, PERMIT_STATE, MONITORING_PERIOD_END_DATE,
              MONITORING_LOCATION_CODE, NMBR_OF_REPORT,
              # discharge point
              PERM_FEATURE_NMBR, PERM_FEATURE_TYPE_CODE,
              # account for different versions of a DMR
              NMBR_OF_SUBMISSION,
              # variables defined by us
              submission_origin, lab_name, identification_source,
              # parameter id variable
              parameter_id, .keep_all = TRUE
            )%>%ungroup()
          print(paste0("Step 1.5 in 1_2",state))
          # 1.5) Concatenate parameter names and parameter values. ---------------------
          dmr_matrix <- dmr_submission_matrix4  %>%
            as.data.table() %>%
            # order the parameters the same way for every DMR
            .[order(dmr_submission_id, parameter_id)] %>%
            # create auxiliary variable to account for reported parameters
            .[, `:=`(parameter_id_reported = ifelse(DMR_VALUE_NMBR == "*", NA, parameter_id))] %>%
            # construct a required parameters variable for each DMR
            .[, `:=`(required_params = concat(parameter_id, sep = "/", na.rm = TRUE),
                     reported_params = concat(parameter_id_reported, sep = "/", na.rm = TRUE),
                     DMR_data = concat(DMR_VALUE_NMBR, sep = "/")),
              by = .(dmr_submission_id)] %>%
            # keep one row for each DMR
            distinct(
              NPDES_PERMIT_ID, PERMIT_STATE, MONITORING_PERIOD_END_DATE,
              MONITORING_LOCATION_CODE, NMBR_OF_REPORT,
              # discharge point
              PERM_FEATURE_NMBR, PERM_FEATURE_TYPE_CODE,
              # account for different versions of a DMR
              NMBR_OF_SUBMISSION,
              # variables defined by us
              submission_origin, lab_name, identification_source,
              # DMR ID variable
              dmr_submission_id,
              # parameter names and values
              required_params, reported_params, DMR_data
            ) %>%
            # note: using the distinct() function above, we convert the data set into a
            # lazy dptlyr, which doesn't work well with the .[,] funcs. of data.table
            as.data.table() %>%
            .[, `:=`(n_NA_params = str_count(DMR_data, "\\*"))] %>%
            .[, `:=`(n_params = str_count(DMR_data, "/") + 1)] %>%
            .[, `:=`(n_value_params = n_params - n_NA_params)] %>%
            .[, `:=`(ttl_n_digits = str_count(DMR_data, "[:digit:]"))] %>%
            as.tibble() %>%
            filter(n_value_params >= min_parameters)
          # 1.5) Finally, remove duplicates from different identification source. ---------------------
          dmr_matrix <- dmr_matrix%>%
            group_by(dmr_submission_id)%>%
            arrange('identification_source',.by_group=TRUE)%>%
            filter(row_number()==1)
          
          print("DMR matrix processed.")
     	  print(paste0("Returning 1_2",state))
          return(dmr_matrix)
  }


# 2) Construct the DMR matrix. -------------------------------------------------
print(paste0("Step 1_2.2 for ", state, "."))

# load data
matched_submissions_for_repeated_dmr_test <-
  vroom(file.path(output_folder,
             state, paste0(state, "_values_for_full_repeated_dmr_test.csv")), 
             col_types="ccccnnDcnccliinddlclcc") %>%
  # format parameter value numbers
  mutate(dmr_value_nmbr = formatC(dmr_value_nmbr),
         dmr_value_nmbr = ifelse(dmr_value_nmbr == "NA", NA, dmr_value_nmbr))




permit_details <-
  read_csv(file.path(shared_data_directory, "icis_permits.csv")) %>%
  distinct(npdes_permit_id, individual_permit_flag, general_permit_flag,
           wastewater_permit_flag, stormwater_permit_flag, major_permit_flag) %>%
  #some permits have multiple rows with differning flag statuses. Here we combine
  # those, assuming if one is on that is right
  group_by(npdes_permit_id)%>%
  summarise(individual_permit_flag = max(individual_permit_flag),
            general_permit_flag = max(general_permit_flag),
            wastewater_permit_flag = max(wastewater_permit_flag),
            stormwater_permit_flag = max(stormwater_permit_flag),
            major_permit_flag = max(major_permit_flag))%>%
  ungroup()%>%
  mutate(
    individual_or_general_permit_var =
      case_when(individual_permit_flag == 1 & general_permit_flag == 0 ~ "Individual",
                individual_permit_flag == 0 & general_permit_flag == 1 ~ "General",
                individual_permit_flag == 1 & general_permit_flag == 1 ~ "Both (?)",
                individual_permit_flag == 0 & general_permit_flag == 0 ~ "Neither (?)"),
    wastewater_or_stormwater_permit_var =
      case_when(wastewater_permit_flag == 1 & stormwater_permit_flag == 0 ~ "Wastewater",
                wastewater_permit_flag == 0 & stormwater_permit_flag == 1 ~ "Stormwater",
                wastewater_permit_flag == 1 & stormwater_permit_flag == 1 ~ "Both (?)",
                wastewater_permit_flag == 0 & stormwater_permit_flag == 0 ~ "Neither (?)"),
    state = str_extract(npdes_permit_id, "^[:alpha:]{2}")) %>%
  filter(state %in% states)

# construct the DMR matrix, keeping every parameter (regardless of whether it's
# reported by a first or third party)
dmr_matrix <-
  #dmrs, min_values, min_detects, min_parameter
  create_dmr_submission_matrix(matched_submissions_for_repeated_dmr_test,
                               config$min_values, config$min_detects, 
                               config$min_parameters)

rm(matched_submissions_for_repeated_dmr_test)
gc()
dmr_matrix <-
  left_join(dmr_matrix, permit_details,
            by = c("NPDES_PERMIT_ID" = "npdes_permit_id"))


write_csv(dmr_matrix, file.path( output_folder, state, paste0("dmr_matrix_",gini_thres,"_",num_unique_thres,".csv")))
print(file.path(output_folder, state, paste0("dmr_matrix_",gini_thres,"_",num_unique_thres,".csv")))
# 3) Update the DMR accounting file. -------------------------------------------

print(paste0("Step 1_2.3 for ", state,"."))

accounting_dmrs <-
  read_csv(file.path(output_folder, state,"dmrs_accounting.csv"))


accounting_dmrs <-
  bind_cols(accounting_dmrs,
            tibble(
              "dmr_matrix" = nrow(dmr_matrix))
  )

print("Done with binding the columns")           
write_csv(accounting_dmrs,
         file.path(output_folder, state, paste0("dmrs_accounting_",gini_thres,"_",num_unique_thres,".csv")))
