################################################################################
# Cleans and merges ICIS-NPDES data; starts DMR accounting.
#
# Cleans ICIS-NPDES DMR data set (1 row per DMR value) and merges this data with
# the DMR submission metadata, which has first-/third-party identifications for
# each submission. Assembles unique DMRs and assigns each an ID. Starts 
# accounting file for DMRs, which tracks how many DMRs are considered at each
# stage of the analysis.
#
# Inputs:
#   - processed/repeated_dmr_test/<state>/<state>_submissions_with_identification.csv
#   - data/ICIS-NPDES/<state>_ICIS-NPDES.csv
#
# Outputs:
#   - processed/repeated_dmr_test/<state>/<state>_values_for_full_repeated_dmr_test.csv
#     (merged NetDMR and ICIS-NPDES data, not including submissions where we
#     cannot determine first- or third-party origins)
#   - processed/repeated_dmr_test/<state>/<state>_dmrs_accounting.csv
#
# Author(s): Vicente Guerra, Nic Rothbacher, Ghazi Randhawa
#
# TO DO:
#   - Why do we have to clean submissions data to get rid of duplicates?
#   - Check if submission metadata is uniquely ID'd by 
#       PERMIT_CD x SUBMITTED_DT x MPED_DT (Section 3).
#   - Do we need 'identification source' column?
#
################################################################################

# 0) Set-up. -------------------------------------------------------------------


# 1) Load data. ----------------------------------------------------------------

print(paste0("Step 1_1.1 for ", state, "."))

submission_metadata <- vroom(file.path(output_folder,state,
                                  paste0(state, "_submissions_with_identification.csv"))) %>%
  # convert dates to class Date
  mutate(SUBMITTED_DT = dmy(SUBMITTED_DT), MPED_DT = dmy(MPED_DT)) %>%
 	 filter(MPED_DT >= time_period_start) %>% 
  mutate(across(everything(), as.character)) %>%
  # mark submissions found in NetDMR metadata (b/c we don't have NetDMR metadata
  # for all submissions)
  mutate(netdmr_dummy = 1)
#51145
submission_metadata <- vroom(file.path(output_folder,state,
                                  paste0(state, "_submissions_with_identification.csv"))) %>%
  # convert dates to class Date
  mutate(SUBMITTED_DT = dmy(SUBMITTED_DT), MPED_DT = dmy(MPED_DT)) %>%
         #filter(MPED_DT >= time_period_start) %>%
  mutate(across(everything(), as.character)) %>%
  # mark submissions found in NetDMR metadata (b/c we don't have NetDMR metadata
  # for all submissions)
  mutate(netdmr_dummy = 1)
#58092

first_party_permits <- read_csv(file.path(output_folder,
                                     "first_party_permits.csv")) %>%
  # mark permits that we assume are first parties based on NetDMR user data
  mutate(netdmr_1p_dummy = 1)

print("Identified NetDMR data loaded.")

values_of_submission_metadata <- vroom(file.path(shared_data_directory,
                                                 "Oct2023-ICIS-NPDES",
                                                 paste0(state,
                                                        "_ICIS-NPDES.csv"))) 
			       
print(paste0("Dimension before filter for values ",dim(values_of_submission_metadata)[1]))
values_of_submission_metadata	<- values_of_submission_metadata %>%  mutate(monitoring_period_end_date = as.Date(as.character(monitoring_period_end_date))) %>%
						filter(monitoring_period_end_date >= time_period_start) %>% distinct()
print(paste0("Dimension after filter for values ",dim(values_of_submission_metadata)[1]))
					
#Load in the GINI calculation
gini <- vroom(file.path(shared_data_directory,"gini_calculation.csv"))
#Excluded parameters with high null limit value proportion 
bad_null_limit_prop <- vroom(file.path(shared_data_directory,"excluded_params_high_null_limit_prop.csv"))
bar_param_codes <- str_pad(bad_null_limit_prop$parameter_code,5,'left', '0')

#Excluded parameters parameter unit description
bad_limit_unit <- vroom(file.path(shared_data_directory,"filter-limit-unit-desc.csv"))$limit_unit_desc


print("ICIS-NPDES data loaded.")

print("All data sets loaded.")


# 2) Clean NetDMR and ICIS-NPDES data. -----------------------------------------

print(paste0("Step 1_1.2 for ", state, "."))

#TODO: 1) Check if older version without 'ands' but with ands has lower number of rows 
      # 2) 
#in this one, we are labelling them in opposite scheme
values_of_submission_metadata_clean <- values_of_submission_metadata %>%
  mutate(across(everything(), as.character)) %>%
  mutate(
    # identify nondetects
    nondetect = case_when(
            #OLD:# if DMR has a value: detect
             # is.na(dmr_value_nmbr) ~ FALSE,
              # if NODI Code is 'B': nondetect
              #nodi_code == "B" ~ TRUE,
              # if value is 'less than this' or 'less than or equal to this': nondetect
             # dmr_value_qualifier_code %in% c("<", "<=") ~ TRUE,
              # else: detect
              #TRUE ~ FALSE)
              #select as False(detect) if the following conditions are full-filled
              #####NEW ONE
              #if the number exists, 
              !is.na(dmr_value_nmbr)  & 
              
              #nodi_code is does not exist
              is.na(nodi_code) & 
              
              #and dmr qualifier code is equal to "=" and 
              dmr_value_qualifier_code == "=" &

              #parameter code is not in the suspicious
              !(parameter_code %in% bar_param_codes) &

              #Exclude parameters that are bad limit units 
              !(limit_unit_desc %in% bad_limit_unit) &

              #limit_value_nmbr is not NA
              !is.na(limit_value_nmbr)  &
              
              #optional montiroing flag is equal to N 
              optional_monitoring_flag == "N" &
            
              #and limit type code is enforced, 
              limit_type_code == "ENF"
                #Then set the flag of nondetect to False
                                ~ FALSE,
            
             #Else, set it as true
            TRUE~TRUE)
    ) %>%
    as_tibble()

#Perform a Many to one left join
values_of_submission_metadata_clean <- values_of_submission_metadata_clean %>% left_join(gini, 
                      by=c('parameter_code',"statistical_base_code","limit_unit_desc")) 

submission_metadata_clean <- submission_metadata %>%
  # sort w/lab names above submissions w/'lab_name' of NA (therefore giving
  # preference to lab identifications)
  arrange(desc(lab_name)) %>%
  # filter out duplicate rows (w/o considering lab name, so could end up with
  # two rows where only difference is between lab names?)
  distinct_at(vars(-lab_name), .keep_all = TRUE) 

tab(submission_metadata, submission_origin)
tab(submission_metadata_clean, submission_origin)

#rm(submission_metadata)
#rm(values_of_submission_metadata)
gc()


# 3) Merge NetDMR and ICIS-NPDES data. -----------------------------------------

print(paste0("Step 1_1.3 for ", state, "."))

values_of_submission_metadata_clean_orig <- values_of_submission_metadata_clean
submission_metadata_clean_orig <- submission_metadata_clean 





# keep only the columns required in the first table
values_of_submission_metadata_clean <- subset(values_of_submission_metadata_clean, 
                                              select = c("npdes_permit_id",
                                                         "permit_state",
                                                         "perm_feature_nmbr",
                                                         "perm_feature_type_code",
                                                         "parameter_code",
                                                         "parameter_desc",
                                                         "value_type_code",
                                                         "dmr_value_nmbr",
                                                         "limit_set_designator",
                                                         "nmbr_of_submission",
                                                         "nmbr_of_report",
                                                         "statistical_base_code",
                                                         "monitoring_period_end_date",
                                                         "monitoring_location_code",
                                                         "nondetect",
                                                         "value_received_date",
                                                         "gini_index",
                                                         "num_distinct_values"))


tab(values_of_submission_metadata_clean,nondetect)
tab(values_of_submission_metadata_clean,nondetect)



# keep only the columns required in the second table
submission_metadata_clean <- subset(submission_metadata_clean,
                                    select= c("PERMIT_CD", "SUBMITTED_DT",
                                              "MPED_DT", "FEATURE_TXT",
                                              "DESIGNATOR_TXT",
                                              "submission_origin",
                                              "lab_name",
                                              "identification_source",
                                              "netdmr_dummy")) %>%
  # drop duplicate rows again - there are now duplicates b/c we've subset
  distinct()

submission_metadata_clean <- submission_metadata_clean %>%
  # sort w/lab names above submissions w/'lab_name' of NA (therefore giving
  # preference to lab identifications)
  arrange(desc(lab_name)) %>%
  # filter out duplicate submissions based on subset of variables we match on
  distinct_at(vars(PERMIT_CD, SUBMITTED_DT, MPED_DT, FEATURE_TXT, DESIGNATOR_TXT),
              .keep_all = TRUE)
  
# match based on the columns that are shared between the tables
matched_submission_metadata <- left_join(values_of_submission_metadata_clean,
                                         submission_metadata_clean,
                                         by = c("npdes_permit_id" = "PERMIT_CD",
                                                "value_received_date" = "SUBMITTED_DT",
                                                "monitoring_period_end_date" = "MPED_DT",
                                                "perm_feature_nmbr" = "FEATURE_TXT",
                                                "limit_set_designator" = "DESIGNATOR_TXT"))
print(dim(matched_submission_metadata))

matched_submission_metadata <- 
  left_join(matched_submission_metadata, first_party_permits,
            by = c("npdes_permit_id" = "PERMIT_CD"))


#Keep only the required dmrs
matched_submission_metadata <- matched_submission_metadata %>% select(
    # permit IDs
    npdes_permit_id, permit_state,
    # feature IDs (discharge point)
    perm_feature_nmbr,
    perm_feature_type_code,
    # parameter variables
    parameter_code, parameter_desc, value_type_code, dmr_value_nmbr,
    statistical_base_code,
    # submission timing variables
    nmbr_of_submission,
    # monitoring variables
    monitoring_period_end_date, monitoring_location_code, nmbr_of_report,
    # variables created in this script
    submission_origin,
    lab_name,
    identification_source,
    nondetect, netdmr_dummy, netdmr_1p_dummy,gini_index,num_distinct_values) %>%
  # if we haven't otherwise coded a submission via NetDMR submission metadata
  # but have assumed that a permit is a first-party permit, then we assume the
  # submission is by the permittee (which we have to do in cases where we're
  # missing NetDMR submission metadata and don't know who submitted the DMR)
  mutate(
    submission_origin = case_when(
      (netdmr_1p_dummy == 1 & is.na(submission_origin)) ~ "Permittee",
       TRUE ~ submission_origin),
    identification_source = case_when(
      (netdmr_1p_dummy == 1 & is.na(identification_source)) ~ "First-party-only NetDMR permit",
      TRUE ~ identification_source)) %>%
  # create a DMR  & assign it an ID: we define a DMR as the set of parameters
  # and its values reported by a permittee for a particular monitoring period
  # end date, monitoring location, and discharge point
  group_by(
    npdes_permit_id, permit_state,
    monitoring_period_end_date,
    monitoring_location_code,
    nmbr_of_report,
    # discharge point
    perm_feature_nmbr, perm_feature_type_code,
    # account for different versions of a DMR
    nmbr_of_submission
    # variables defined by us
    #submission_origin, lab_name, identification_source
    ) %>%
  mutate(dmr_submission_id = cur_group_id()) %>%
  ungroup() %>%
  # add value_type_code description, based on:
  # 1. The ICIS Schema User Guide, p. 8-93
  #    (https://manualzz.com/doc/7492412/user-s-guide---the-exchange-network)
  # 2. Addendum to Appendix C of the PCS Policy Statement: Minimum ICIS-NPDES
  #    Data Elements Comparable to PCS WENDB and other System-Required
  #    ICIS-NPDES Data Elements (2007)
  #    (https://www.epa.gov/sites/default/files/2013-10/documents/icis-addendum-attachment.pdf)
  mutate(
    value_type_code_desc =
      case_when(str_detect(value_type_code, "Q1") ~ "Quantity Avg",
                str_detect(value_type_code, "Q2") ~ "Quantity Max",
                str_detect(value_type_code, "C1") ~ "Concentration Min",
                str_detect(value_type_code, "C2") ~ "Concentration Max",
                str_detect(value_type_code, "C3") ~ "Concentration Avg"))


gc()

# check number of DMRs that have multiple submission origins (before we assign
# a single submission origin to them)
split_dmrs <- matched_submission_metadata %>%
  group_by(dmr_submission_id) %>%
  summarise(n_origins = n_distinct(submission_origin),
            n_labs = n_distinct(lab_name, na.rm = TRUE)) %>%
  filter((n_origins > 1) | (n_labs > 1))
n_dmrs_split = length(unique(split_dmrs$dmr_submission_id))
multi_origin_submissions <- (split_dmrs %>% filter(n_origins > 1))
multi_lab_submissions <- (split_dmrs %>% filter(n_labs > 1))


# in some cases, both a third party and the permittee (or multiple third
# parties) were involved with a submission - when that happens, we'll go ahead
# & assign the whole submission to the third party, since the third party had
# some degree of involvement (and for multiple third parties, we'll assign the
# submission to the third party that submitted more values)
matched_submission_metadata <- matched_submission_metadata %>%
  group_by(dmr_submission_id) %>%
  mutate(
    # if any of the values were submitted by a lab, assign the whole DMR to be 
    # of lab origin
    submission_origin = case_when(
      any(submission_origin=="Lab") ~ "Lab",
      TRUE ~ submission_origin),
    #if any of the values were coded manually, assign everything to be coded manually
    # this can be done because this mutate only does anything where there's a
    # lab/manually coding involved
    identification_source = case_when(
      any(identification_source=="Manually coded at least one user") ~ "Manually coded at least one user",
          TRUE ~ identification_source),
    multi_origin = ifelse((dmr_submission_id %in% multi_origin_submissions$dmr_submission_id), TRUE, FALSE),
    # if there are multiple labs, get the lab that submitted more of the values
    # (in case of ties, pick randomly)
    primary_lab = ifelse(
      any(submission_origin=="Lab"),
      names(sort(rank(table(lab_name), ties.method='random'), decreasing=TRUE))[1],
      NA),
    multi_lab = ifelse((dmr_submission_id %in% multi_lab_submissions$dmr_submission_id), TRUE, FALSE)
    ) %>%
  select(-lab_name) %>%  # drop the value-specific lab names
  rename(lab_name = primary_lab)  # assign primary lab name to be overall lab name

matched_submission_metadata <- 
  # merge with statistical base code description data (from ICIS-NPDES)
  left_join(matched_submission_metadata,read_csv(file.path(shared_data_directory,
                               "statistical_base_code_descriptions.csv")) %>%
              select(statistical_base_code, statistical_base_long_desc),
            by = "statistical_base_code") %>%
  # create parameter IDs and concatenate parameter descriptions
  mutate(
    parameter_id =
      paste(parameter_code, value_type_code, statistical_base_code, sep = "."),
    parameter_description =
      paste(parameter_desc, value_type_code_desc, statistical_base_long_desc,
            sep = "-")
  ) %>%
  select(-c(parameter_code, value_type_code, statistical_base_code,
            parameter_desc, value_type_code_desc, statistical_base_long_desc))

# how many values are we missing submission origins for?
tab(matched_submission_metadata, submission_origin)

# save data
matched_submission_metadata %>% distinct() %>%
  # only keeping DMR values we could ID submission origins for
  filter(!is.na(submission_origin)) %>%
  vroom_write(file.path(output_folder, state,
                   paste0(state, "_values_for_full_repeated_dmr_test.csv")))


matched_submission_metadata %>% distinct() %>%
  # only keeping DMR values we couldn't ID submission origins for
  filter(is.na(submission_origin)) %>%
  vroom_write(file.path(output_folder, state,
                   paste0(state, "_values_for_full_repeated_dmr_test_badorigin.csv")))




# 4) Start the DMR accounting. -------------------------------------------------

print(paste0("Step 1_1.4 for ", state, "."))

accounting_dmrs <-
  tibble(
    # all DMRs in ICIS-NPDES
    dmrs_full_icisnpdes = nrow(distinct(matched_submission_metadata, dmr_submission_id)),
    # number of DMRs with split origins (i.e., both third-party & permittee
    # submitted values)
    dmrs_split = length(unique(split_dmrs$dmr_submission_id)),
    dmrs_multi_origin = length(unique(multi_origin_submissions$dmr_submission_id)),
    dmrs_multi_lab = length(unique(multi_lab_submissions$dmr_submission_id)),
    # all DMRs for which there is NetDMR metadata / we assumed first-party status
    dmrs_merge_netdmr_icisnpdes = nrow(distinct(matched_submission_metadata %>%
                                                filter(netdmr_dummy == 1 | netdmr_1p_dummy == 1),
                                                dmr_submission_id)),
    # all DMRs for which we ID'd submission origins based on NetDMR metadata
    dmrs_merge_netdmr_icisnpdes_identified = nrow(distinct(matched_submission_metadata %>%
                                                           filter((netdmr_dummy == 1 | netdmr_1p_dummy == 1),
                                                                  !is.na(submission_origin)),
                                                           dmr_submission_id)))

# write DMR accounting table to file
write_csv(accounting_dmrs,
          file.path(output_folder, state,
               "dmrs_accounting.csv"))
