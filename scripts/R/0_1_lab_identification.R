################################################################################
# Merges user first- and third-party identifications with NetDMR metadata.
#
# This script merges the results of our first- vs. third-party coding
# (completed by hand) with NetDMR user data to code users (and their associated
# DMR submissions) as either first or third parties.
# There are five key steps:
#   1. Read in & clean labels from first- vs. third-party user coding.
#   2. Get full lists of coded organization names and domains.
#   3. Merge coding into users file.
#   4. Link saved & signed NetDMR users to NetDMR submissions.
#   5. Determine origin of each submission.
#
# Inputs:
#   NetDMR metadata (obtained via EPA SQL queries):
#     - NetDMR submissions data by state (raw data stored in Google Drive)
#     - NetDMR all users data (raw data stored in Google Drive)
#   Hand-collected data:
#     - a) Hand-collected coding: whether EMAILS of users that were marked as
#          "3rd party providers" in NetDMR are actually associated with
#          third-party labs (lab_users_observation...)
#     - b) Hand-collected coding: whether corporate DOMAINS from emails of
#          users not in a) are associated with third-party labs
#          (corp_domains_not_in_edit_3p...)
#     - c) First batch of hand-collected coding: whether some corporate DOMAINS
#          are associated with a third-party lab (identified_domains_feb2021),
#          which was necessary as some were not accounted for by a) and b) (not
#          totally clear why)
#     - d) Hand-collected coding: whether ORGANIZATION NAMES that were in
#          neither a) nor b) (because the related users did not have corporate
#          emails) are associated with third-party labs (other_orgs...)
#     - e) Hand-collected coding: additional domains and organizations that
#          weren't caught by first four files (NYU_labels_domains.xlsx &
#          NYU_labels_organizations.xlsx)
#     - f) Hand-collected coding: redone labels that supersede a) through d),
#          which were redone by Nic and Maggie and cover a subset of the 
#          emails/domains/organizations in a) through d)
#          ("full_list_cleaned.csv")
#
# Outputs:
#   - List of permits that never use third parties (first_party_permits.csv)
#   - NetDMR submissions coded as first-/third-party, by state
#     (<state>_submissions_with_identification.csv)
#
# Author(s): Vicente Guerra, Maggie Hilderbran
#
# TO DO:
#   - Issue: contractors may have emails w/domains of the org. that hired them
#     (e.g., case of @nasa.gov getting labeled as both a first and third party)
#   - What happens when we have repeated standardized names across multiple
#     states (i.e., there are orgs. with the same names that are in different
#     states)?
#
################################################################################

# 0) Set-up. -------------------------------------------------------------------

# two settings: FALSE to create user coding for intercoder reliability check
# (i.e., the coding as if the undergrads were the only ones doing it), and TRUE
# for our final analysis (in which we want to use the best-quality data we have)
USE_REDONE <- TRUE # whether to incorporate redone labels from Maggie & Nic
USE_CLEANED <- TRUE # whether to use original or cleaned files from undergrads

# if third_party_dmr/processed/repeated_dmr_test doesn't yet exist, create dir.
if (dir.exists(output_folder) == FALSE) {
  dir.create( output_folder)
}

# set list of generic email domains (compiled by us)
generic_domains <- c("aol.com",
                     "att.net",
                     "bellsouth.net",
                     "blueriver.net",
                     "cableone.net",
                     "charter.net",
                     "comcast.net",
                     "gmail.com",
                     "gorge.net",
                     "frontier.com",
                     "hotmail.com",
                     "icloud.com",
                     "live.com",
                     "madisontelco.com",
                     "mail.com",
                     "mchsi.com",
                     "metrocast.net",
                     "msn.com",
                     "nwcable.net",
                     "optonline.net",
                     "outlook.com",
                     "pstel.net",
                     "roadrunner.com",
                     "sbcglobal.net",
                     "suddenlinkmail.com",
                     "traceroad.net",
                     "tvn.net",
                     "verizon.net",
                     "windstream.net",
                     "yahoo.com"
                     )
# turn generic domains list into a regex for filtering - note that here we're
# accounting for cases where the entire 'domain' field is the generic domain and
# where there might be subdomains before the generic domain (example: should
# consider frontier.com to be a generic domain, but not hollyfrontier.com)
generic_domains_regex <- paste0(c(paste0('\\.', paste0(generic_domains, collapse='|\\.')),
                                   paste0('^', paste0(generic_domains, collapse='|^'))), collapse='|')

# read in NetDMR submissions metadata
if (state %in% other_states) {
  netdmr_metadata_files <- list.files(file.path(shared_data_directory,
                                                "EPA_netdmr_metadata",
                                                "Other_states"),
                                      full.names = TRUE)
} else {
  netdmr_metadata_files <- list.files(file.path(shared_data_directory,
                                                "EPA_netdmr_metadata",
                                                state),
                                      full.names = TRUE)
}
submissions_metadata <- map_dfr(netdmr_metadata_files,
                  readxl::read_xlsx)

# if a small state: keep only submissions metadata for selected state (file
# contains data for multiple states)
if (state %in% other_states) {
  submissions_metadata <- submissions_metadata %>%
    mutate(permit_state = str_extract(PERMIT_CD, "^.{2}")) %>%
    filter(permit_state == state) %>%
    select(-permit_state)
}

# read in NetDMR users data
netdmr_user_files <- list.files(file.path(shared_data_directory,
                                          "EPA_netdmr_metadata",
                                          "users"),
                                full.names = TRUE)
users_all <- map_dfr(netdmr_user_files,
                     readxl::read_xlsx) %>%
  mutate(domain = str_extract(EMAIL_TXT, "(?<=@).*"))

users <- users_all %>%
  group_by(USER_ID, EMAIL_TXT, ORGANIZATION_TXT) %>%
  mutate(n_permits = n_distinct(PERMIT_CD)) %>%
  distinct(USER_ID, EMAIL_TXT, ORGANIZATION_TXT, domain, n_permits) %>%
  mutate(across(.cols = c(domain),
                ~str_trim(str_to_lower(.x))))


# 1) Reading in & cleaning labels from first- vs. third-party user coding. -----

# 1a) REDONE LABELS: by Nic & Maggie, superseding initial undergrad coding. ----
# reading these in first so they can be merged into UG files as they're read in

redone_labels <- read.csv(file.path(shared_data_directory, "labels_cleaned",
                                    "full_list_cleaned.csv")) %>%
  rename(standardized_name = "name") %>%
  mutate(across(.cols = c(standardized_name, link),
                ~str_trim(str_to_lower(.x)))) %>%
  mutate(is_3p = case_when(none_of_the_above != 0 ~ "u",
                           permittee != 0 & (lab != 0 | third_party != 0 |
                                             operator != 0) ~ "u",
                           permittee != 0 ~ "n",
                           lab != 0 ~ "y",
                           third_party != 0 ~ "y",
                           operator != 0 ~ "y",
                           flag != 0 ~ "f")) %>%  # keep permanent flags as 'f'
  select(standardized_name, is_3p) %>%
  distinct()  # remove duplicate labels


# 1b) LAB USERS: users ID'd as third parties via NetDMR permissions. -----------
# these cover all users with edit permissions flagged as “3rd party data
# providers” in NetDMR, sorted by the number of unique permits for which
# they have edit permissions (NB: 'lab_users_observation' file is the
# labeled version of '3p_edit_emails.csv')

print("NB: Standardized names are only done for third-party identifications.")

if (USE_CLEANED) {
  thirdp_edit_emails <- read_xlsx(file.path(shared_data_directory,
                                            "labels_cleaned",
                                            "lab_users observation_08162021_cleaned.xlsx"))
} else {
  thirdp_edit_emails <- read_xlsx(file.path(shared_data_directory,
                                            "labels_uncleaned",
                                            "lab_users observation_08162021.xlsx"))
}
thirdp_edit_emails <- thirdp_edit_emails %>%
  rename(is_lab = "Independent Commercial Lab?",
         standardized_name = "Standardized Name") %>%
  mutate(across(.cols = c(EMAIL_TXT, domain,
                          standardized_name, is_lab),
                ~str_trim(str_to_lower(.x)))) %>%
  mutate(is_lab = case_when(is_lab == "no" ~ "n",
                            is_lab == "yes" ~ "y",
                            is_lab == "unclear" ~ "u",
                            TRUE ~ is_lab)) %>%
  select(EMAIL_TXT, domain, organization, is_lab, standardized_name) %>%
  rename(is_3p = is_lab) 

# final list of emails & third-party coding for this file (NB: this is the only
# file for which we ended up with coded EMAIL ADDRESSES, and so we want to take
# advantage of this by holding onto those email addresses to merge back in,
# prioritizing above more general domain/organization coding)
emails_coded_thirdp <- thirdp_edit_emails %>%
  distinct(EMAIL_TXT, is_3p, standardized_name) %>%
  group_by(EMAIL_TXT, standardized_name) %>%
  arrange(desc(is_3p), standardized_name) %>%
  ungroup() %>%
  select(EMAIL_TXT, standardized_name, is_3p) %>%
  unique()

if (USE_REDONE) {
  # now we return to our file and merge in the redone labels
  thirdp_edit_emails <- thirdp_edit_emails %>%
    rename(is_lab_UG = is_3p) %>%
    left_join(redone_labels, by = "standardized_name") %>%
    mutate(is_3p_final = coalesce(is_3p, is_lab_UG)) %>%  # redone supersede UG
    select(-c(is_lab_UG, is_3p)) %>%
    rename(is_3p = is_3p_final) %>%
    unique()
}

# check that standardized names are actually standard & if not the case, go back
# to file and do it manually
nonstandard_thirdp_edit_emails <- thirdp_edit_emails %>%
  distinct(domain, is_3p, standardized_name) %>%
  filter(is_3p == "y") %>%  # only standardized for third parties
  group_by(domain) %>%
  filter(n() > 1 | is.na(standardized_name)) %>%
  filter(!str_detect(domain, paste(generic_domains_regex, collapse = "|")))
try(if (nrow(nonstandard_thirdp_edit_emails) > 0)
    stop("Standardize organization names in coded file."))

# final list of domains & third-party coding for this file
domains_coded_thirdp <- thirdp_edit_emails %>%
  distinct(domain, is_3p, standardized_name) %>%
  group_by(domain) %>%
  # keep only non-generic domains
  filter(!str_detect(domain, paste(generic_domains_regex, collapse = "|"))) %>%
  arrange(desc(is_3p), standardized_name) %>%
  ungroup() %>%
  unique()

# final list of organization names & third-party coding for this file
orgs_coded_thirdp <- thirdp_edit_emails %>%
  distinct(organization, domain, standardized_name, is_3p) %>%
  group_by(organization, standardized_name) %>%
  arrange(desc(is_3p), standardized_name) %>%
  ungroup() %>%
  select(organization, standardized_name, is_3p) %>%
  unique()


# 1c) CORP. DOMAINS: corporate domains not present in '3p_edit_emails.csv.' ----
# these are sorted by number of unique permits for which each domain's accounts
# have permissions

if (USE_CLEANED) {
  corp_domains <- read_xlsx(file.path(shared_data_directory, "labels_cleaned",
                                      "corp_domains_not_in_edit_3p_complete_cleaned.xlsx"))
} else{
  corp_domains <- read_xlsx(file.path(shared_data_directory, "labels_uncleaned",
                                      "corp_domains_not_in_edit_3p_complete.xlsx"))
}

corp_domains <- corp_domains %>%
  rename(is_lab = "Lab (Y/N)",
         standardized_name = "Lab Name") %>%
  select(domain, is_lab, standardized_name) %>%
  mutate(across(.cols = c(domain, standardized_name, is_lab),
                ~str_trim(str_to_lower(.x)))) %>%
  mutate(is_lab = case_when(TRUE ~ is_lab)) %>%
  distinct() %>%
  # don't consider the generic domains
  filter(!str_detect(domain, paste(generic_domains_regex, collapse = "|"))) %>%
  rename(is_3p = is_lab) 

if (USE_REDONE) {
# merge in redone labels
corp_domains <- corp_domains %>%
  rename(is_lab_UG = is_3p) %>%
  left_join(redone_labels, by = "standardized_name") %>%
  mutate(is_3p_final = coalesce(is_3p, is_lab_UG)) %>%  # redone supersede UG
  select(-c(is_lab_UG, is_3p)) %>%
  rename(is_3p = is_3p_final) %>%
  unique()
}

# check that standardized names are actually standard & if not the case, go back
# to file and do it manually
nonstandard_corp_domains <- corp_domains %>%
  distinct(domain, is_3p, standardized_name) %>%
  filter(is_3p == "y") %>%  # only standardized for third parties
  group_by(domain) %>%
  filter(n() > 1 | is.na(standardized_name)) %>%
  filter(!str_detect(domain, paste(generic_domains_regex, collapse = "|")))
try(if (nrow(nonstandard_thirdp_edit_emails) > 0)
  stop("Standardize organization names in coded file."))

# final list of domains & third-party coding for this file
domains_coded_corp <- corp_domains


# 1d) OTHER ORGS: All other org. names. ----------------------------------------
# includes orgs. that didn’t have email addresses in the first file or email
# domains in second, sorted by number of unique permits (this catches any
# generic-domain third parties that don’t identify as "3rd party data
# providers,” as well as any organization-domain combinations not in
# 'corp_domains')

if (USE_CLEANED) {
  other_orgs <- read_xlsx(file.path(shared_data_directory, "labels_cleaned",
                                    "other_orgs_08_16_2021_cleaned.xlsx"))
} else{
  other_orgs <- read_xlsx(file.path(shared_data_directory, "labels_uncleaned",
                                    "other_orgs_08_16_2021.xlsx"))
}

other_orgs <- other_orgs %>%
  rename(is_lab = "Lab (Y/N)",
         standardized_name = "Lab Name") %>%
  mutate(across(.cols = c(is_lab, standardized_name,
                          domains, emails),
                ~str_trim(str_to_lower(.x)))) %>%
  mutate(is_lab = case_when(is_lab == "no" ~ "n",
                            is_lab == "yes" ~ "y",
                            is_lab == "unclear" ~ "u",
                            TRUE ~ is_lab)) %>%
  select(ORGANIZATION_TXT, standardized_name, is_lab, Match, domains, emails) %>%
  separate_rows(domains, sep = ",\\s+") %>%
  separate_rows(emails, sep = ",\\s+") %>%
  mutate(domain = str_extract(emails, "[^@]+$")) %>%
  distinct() %>%
  rename(is_3p = is_lab) 

if (USE_REDONE) {
# merge in redone labels
other_orgs <- other_orgs %>%
  rename(is_lab_UG = is_3p) %>%
  left_join(redone_labels, by = "standardized_name") %>%
  mutate(is_3p_final = coalesce(is_3p, is_lab_UG)) %>%  # redone supersede UG
  select(-c(is_lab_UG, is_3p)) %>%
  rename(is_3p = is_3p_final) %>%
  unique()
}

# check that standardized names are actually standard & if not the case, go back
# to file and do it manually
nonstandard_other_orgs <- other_orgs %>%
  distinct(domain, is_3p, standardized_name) %>%
  filter(is_3p == "y") %>%  # only standardized for third parties
  group_by(domain) %>%
  filter(n() > 1 | is.na(standardized_name)) %>%
  filter(!str_detect(domain, paste(generic_domains_regex, collapse = "|")))
try(if (nrow(nonstandard_thirdp_edit_emails) > 0)
  stop("Standardize organization names in coded file."))

# final list of domains & third-party coding for this file
domains_coded_other <- other_orgs %>%
  distinct(ORGANIZATION_TXT, domain, standardized_name, is_3p) %>%
  group_by(domain) %>%
  # don't consider the generic domains
  filter(!str_detect(domain, paste(generic_domains_regex, collapse = "|"))) %>%
  arrange(desc(is_3p), standardized_name) %>%
  ungroup() %>%
  unique()

# final list of organization names & third-party coding for this file
orgs_coded_other <- other_orgs %>%
  distinct(ORGANIZATION_TXT, domain, standardized_name, is_3p) %>%
  group_by(ORGANIZATION_TXT, standardized_name) %>%
  arrange(desc(is_3p), standardized_name) %>%
  ungroup() %>%
  select(ORGANIZATION_TXT, standardized_name, is_3p) %>%
  unique()


# 1e) ADD'L NYU LABELS: users not labeled by previous coding processes. --------
# there are two files - one with labels for domains, and another with labels
# for organizations

# first, deal with coded domains file
if (USE_CLEANED) {
  domains_coded_NYU <- read_xlsx(file.path(shared_data_directory, "labels_cleaned",
                                           "NYU_labels_domains_cleaned.xlsx"))
} else{
  domains_coded_NYU <- read_xlsx(file.path(shared_data_directory, "labels_uncleaned",
                                           "NYU_labels_domains.xlsx"))
}
domains_coded_NYU <- domains_coded_NYU %>%
  rename(domain = "Domain",
         is_3p = "First (permitee)/Third Party/FLAG",  # yes, it's misspelled
         standardized_name = "Standardized Name") %>%
  mutate(is_3p = case_when(is_3p == "First (Permitee)" ~ "n",
                           is_3p == "Third" ~ "y",
                           # in this one, 'FLAG' functions as 'unsure'
                           is_3p == "FLAG" ~ "u",
                           TRUE ~ is_3p)) %>%
  mutate(across(.cols = c(domain, is_3p, standardized_name),
                ~str_trim(str_to_lower(.x)))) %>%
  # filter out generic domains
  filter(!str_detect(domain, paste(generic_domains_regex, collapse = "|"))) %>%
  select(standardized_name, domain, is_3p) %>%
  # remove duplicated rows (there are a couple of repeated domains)
  distinct()

# now, read in file for coded organization names
if (USE_CLEANED) {
  orgs_coded_NYU <- read_xlsx(file.path(shared_data_directory, "labels_cleaned",
                                  "NYU_labels_organizations_cleaned.xlsx"))
} else{
  orgs_coded_NYU <- read_xlsx(file.path(shared_data_directory, "labels_uncleaned",
                                        "NYU_labels_organizations.xlsx"))
}
orgs_coded_NYU <- orgs_coded_NYU %>%
  rename(is_3p = "Type",
         standardized_name = "Standardized Name") %>%
  mutate(is_3p = case_when(is_3p == "permittee" ~ "n",
                           is_3p == "third-party" ~ "y",
                           is_3p == "unsure" ~ "u",
                           is_3p == "bad" ~ "f",
                           TRUE ~ is_3p)) %>%
  mutate(across(.cols = c(is_3p, standardized_name),
                ~str_trim(str_to_lower(.x)))) %>%
  select(ORGANIZATION_TXT, standardized_name, is_3p) %>%
  # remove duplicated rows (in case we have duplicate orgs.)
  distinct()


# 2) Get full lists of coded emails, org. names, and domains. ------------------

# emails coded in lab users file
emails_coded_all <- emails_coded_thirdp
# check for emails with multiple rows from lab users file (would have happened
# if coded multiple times)
emails_coded_all_dups <- emails_coded_thirdp %>%
  group_by(EMAIL_TXT) %>%
  filter(n() > 1) %>%
  arrange(desc(is_3p), standardized_name) %>%
  ungroup()
# domains w/different first-/third-party coding
emails_coded_all_dups_is_3p <- emails_coded_all_dups %>%
  distinct(EMAIL_TXT, is_3p) %>%
  group_by(EMAIL_TXT) %>%
  filter(n() > 1)
# domains w/different standardized names
emails_coded_all_dups_standardized_name <- emails_coded_all_dups %>%
  distinct(EMAIL_TXT, standardized_name) %>%
  group_by(EMAIL_TXT) %>%
  filter(n() > 1)
# the emails with multiple rows are ones that are coded differently --> we'll
# assume that we're unsure about those ('u')
emails_coded_all <- emails_coded_all %>%
  mutate(is_3p = case_when(EMAIL_TXT %in%
                             emails_coded_all_dups$EMAIL_TXT ~ "u",
                           TRUE ~ is_3p)) %>%
  mutate(standardized_name = case_when(EMAIL_TXT %in% emails_coded_all_dups$EMAIL_TXT ~ NA_character_,
                                       TRUE ~ standardized_name)) %>%
  distinct()

# all domains that were coded in previous files
domains_coded_all <- domains_coded_thirdp %>%
  full_join(domains_coded_corp, by = "domain") %>%
  full_join(domains_coded_other, by = "domain") %>%
  full_join(domains_coded_NYU, by = "domain") %>%
  # dealing with when domain has been labeled in multiple files (or multiple
  # times in the same file)
  mutate(is_3p = case_when(
    # assumption: if never coded, mark as 'uncoded'
    is.na(is_3p.x) & is.na(is_3p.y) & is.na(is_3p.x.x) & is.na(is_3p.y.y) ~ 'uncoded',
    # assumption: if coded 'u' in all files, code as unsure/unknown ('u')
    is_3p.x == "u" & is_3p.y == "u" & is_3p.x.x == "u" & is_3p.y.y == "u" ~ "u",
    # assumption: if coded as 'f' in any file, code as flag ('f')
    is_3p.x == "f" | is_3p.y == "f" | is_3p.x.x == "f" | is_3p.y.y == "f" ~ "f",
    # assumption: if coded 'y' in any file, code it as a lab ('y')
    is_3p.x == "y" | is_3p.y == "y" | is_3p.x.x == "y" | is_3p.y.y == "y" ~ "y",
    # assumption: else, code it as 'n'
    TRUE ~ "n")) %>%
  select(-c(is_3p.x, is_3p.y, is_3p.x.x, is_3p.y.y)) %>%
  # choice: prioritize standardized names in order of full joins
  mutate(standardized_name = coalesce(standardized_name.x, standardized_name.y,
                                      standardized_name.x.x,
                                      standardized_name.y.y)) %>%
  select(-c(standardized_name.x, standardized_name.y, standardized_name.x.x,
            standardized_name.y.y)) %>%
  distinct(domain, standardized_name, is_3p)

# check for domains with multiple rows (would have happened if coded within
# same file, such that the coalescing wouldn't have cut them)
domains_coded_all_dups <- domains_coded_all %>%
  group_by(domain) %>%
  filter(n() > 1) %>%
  arrange(desc(is_3p), standardized_name) %>%
  ungroup()
# domains w/different first-/third-party coding
domains_coded_all_dups_is_3p <- domains_coded_all_dups %>%
  distinct(domain, is_3p) %>%
  group_by(domain) %>%
  filter(n() > 1)
# domains w/different standardized names
domains_coded_all_dups_standardized_name <- domains_coded_all_dups %>%
  distinct(domain, standardized_name) %>%
  group_by(domain) %>%
  filter(n() > 1)
# the domains with multiple rows are ones that are coded differently --> we'll
# assume that we're unsure about those ('u')
domains_coded_all <- domains_coded_all %>%
  mutate(is_3p = case_when(domain %in%
                             domains_coded_all_dups$domain ~ "u",
                           TRUE ~ is_3p)) %>%
  mutate(standardized_name = case_when(domain %in% domains_coded_all_dups$domain ~ NA_character_,
                                       TRUE ~ standardized_name)) %>%
  distinct()

# all org. names that were coded in previous files
orgs_coded_all <- orgs_coded_thirdp %>%
  full_join(orgs_coded_other, by = c("organization" = "ORGANIZATION_TXT")) %>%
  full_join(orgs_coded_NYU, by = c("organization" = "ORGANIZATION_TXT")) %>%
  # dealing with when domain has been labeled in multiple files (or multiple
  # times in the same file)
  mutate(is_3p_final = case_when(
    # assumption: if never coded, mark as 'uncoded'
    is.na(is_3p.x) & is.na(is_3p.y) & is.na(is_3p) ~ 'uncoded',
    # assumption: if coded 'u' in all files, code as unsure/unknown ('u')
    is_3p.x == "u" & is_3p.y == "u" & is_3p == "u" ~ "u",
    # assumption: if coded as 'f' in any file, code as flag ('f')
    is_3p.x == "f" | is_3p.y == "f" | is_3p == "f" ~ "f",
    # assumption: if coded 'y' in any file, code it as a lab ('y')
    is_3p.x == "y" | is_3p.y == "y" | is_3p == "y" ~ "y",
    # assumption: else, code it as 'n'
    TRUE ~ "n")) %>%
  # choice: prioritize standardized names in order of full joins
  mutate(standardized_name_final = coalesce(standardized_name.x, standardized_name.y,
                                      standardized_name)) %>%
  select(-c(is_3p.x, is_3p.y, is_3p, standardized_name.x, standardized_name.y,
            standardized_name)) %>%
  rename(is_3p = is_3p_final, standardized_name = standardized_name_final) %>%
  rename(ORGANIZATION_TXT = organization) %>%
  distinct()

# check for orgs./standardized names with multiple rows (would have happened if
# coded within same file, such that the coalescing wouldn't have cut them)
orgs_coded_all_dups <- orgs_coded_all %>%
  group_by(ORGANIZATION_TXT) %>%
  filter(n() > 1) %>%
  arrange(desc(is_3p), standardized_name) %>%
  ungroup()
# org. names w/different first-/third-party coding
orgs_coded_all_dups_is_3p <- orgs_coded_all_dups %>%
  distinct(ORGANIZATION_TXT, is_3p) %>%
  group_by(ORGANIZATION_TXT) %>%
  filter(n() > 1)
# org. names w/different standardized names
orgs_coded_all_dups_standardized_name <- orgs_coded_all_dups %>%
  distinct(ORGANIZATION_TXT, standardized_name) %>%
  group_by(ORGANIZATION_TXT) %>%
  filter(n() > 1)
# the org. names with multiple rows are ones that are coded differently --> we'll
# assume that we're unsure about those ('u')
orgs_coded_all <- orgs_coded_all %>%
  mutate(is_3p = case_when(ORGANIZATION_TXT %in%
                             orgs_coded_all_dups$ORGANIZATION_TXT ~ "u",
                           TRUE ~ is_3p)) %>%
  mutate(standardized_name = case_when(ORGANIZATION_TXT %in% orgs_coded_all_dups$ORGANIZATION_TXT ~ NA_character_,
                                       TRUE ~ standardized_name)) %>%
  distinct()


# 3) Merge coding into users file. ---------------------------------------------

users_coded <- users %>%
  left_join(domains_coded_all, by = "domain") %>%
  left_join(orgs_coded_all, by = "ORGANIZATION_TXT") %>%
  distinct() %>%
  # collapsing coding by domain & by org.
  mutate(is_3p = case_when(
    # assumption: if not coded in either file, mark as uncoded
    is.na(is_3p.x) & is.na(is_3p.y)  ~ "uncoded",
    # assumption: if coded 'u' in both files, code as unsure/unknown ('u')
    is_3p.x == "u" & is_3p.y == "u"  ~ "u",
    # assumption: if coded 'u' in one file and NA in the other, mark as 'u'
    is.na(is_3p.x) & is_3p.y == "u"  ~ "u",
    is_3p.x == "u" & is.na(is_3p.y)  ~ "u",
    # assumption: if coded 'f' in either file, code it as a flag ('f')
    is_3p.x == "f" | is_3p.y == "f"  ~ "f", 
    # assumption: if domain is coded, we take that
    is_3p.x == "y" ~ "y",
    is_3p.x == "n" ~ "n",
    # assumption: we apply org. names only if domain is uncoded
    (is_3p.x == "u" | is.na(is_3p.x)) & is_3p.y == "y" ~ "y",
    (is_3p.x == "u" | is.na(is_3p.x)) & is_3p.y == "n" ~ "n",
    # assumption: else, code it as 'n'
    TRUE ~ "n")) %>%
  mutate(identification_source = case_when((is_3p.x == "y" | is_3p.x == "n") & (!is.na(is_3p.y)) ~ "Both domain and org manually coded (took domain)",
                                           (is_3p.x == "y" | is_3p.x == "n") & is.na(is_3p.y) ~ "Domain manually coded",
                                           (is.na(is_3p.x) | is_3p.x == "u") & (is_3p.y == "y" | is_3p.y == "n") ~ "Org manually coded")
         ) %>%
  select(-c(is_3p.x, is_3p.y)) %>%
  # assumption: prioritize standardized names w/domains file first
  mutate(standardized_name = coalesce(standardized_name.x,
                                      standardized_name.y)) %>%
  select(-c(standardized_name.x, standardized_name.y)) 

# now add in coded emails from lab users file - we add these at the end b/c we
# want them to supersede any other coding (they're the most precise labels b/c
# they're by individual email addresses)
users_coded <- users_coded %>%
  left_join(emails_coded_all, by = "EMAIL_TXT") %>%
  distinct() %>%
  mutate(is_3p = case_when(
    # if coded in lab users file differently from in other files (and coded as
    # either 'y' or 'n,' because we don't want to overwrite with uncertainty if
    # we had certainty elsewhere), then follow coding from lab users file
    (is_3p.y == "y" | is_3p.y == "n") ~ is_3p.y,
    TRUE ~ is_3p.x)) %>%
  mutate(identification_source = case_when(is_3p.y == "y" | is_3p.y == "n" ~ "Email manually coded",
         TRUE ~ identification_source)) %>%
  select(-c(is_3p.x, is_3p.y)) %>%
# assumption: prioritize standardized names w/emails file first
  mutate(standardized_name = coalesce(standardized_name.y,
                                      standardized_name.x)) %>%
  select(-c(standardized_name.x, standardized_name.y)) 

tab(users_coded, is_3p)

# check that all third-party users have a standardized name
users_coded_3p_no_name <- users_coded %>%
  filter(is_3p == "y") %>%
  filter(is.na(standardized_name))

# merge back into larger users file
users_all_coded <- users_all %>%
  left_join(users_coded, by = "USER_ID") %>%
  select(-c(EMAIL_TXT.y, ORGANIZATION_TXT.y, domain.y)) %>%
  rename(domain = "domain.x")


# 4) Assume that uncoded single-permit users are first parties. ----------------

# get lists of first- and third- party users
# NB: dropping 'u' users for now
users_coded_1p <- users_all_coded %>%
  filter((is_3p == "n"))
users_coded_3p <- users_all_coded %>%
  filter(is_3p == "y")

# get list of users associated w/just one permit
single_permit_users <- users_all %>%
  group_by(USER_ID) %>%
  summarise(n_permits = n_distinct(PERMIT_CD)) %>%
  filter(n_permits == 1)
# filter single-permit user list to only include those we didn't code ourselves
single_permit_users_uncoded <- single_permit_users %>%
  filter(!(USER_ID %in% users_coded_1p$USER_ID) & !(USER_ID %in% users_coded_3p$USER_ID))

# assume that users associated w/one permit are first parties (if not otherwise
# coded)
users_coded <- users_coded %>%
  mutate(is_3p = case_when(USER_ID %in% 
                             single_permit_users_uncoded$USER_ID ~ "n",
                           TRUE ~ is_3p),
         identification_source = case_when(USER_ID %in% 
                                             single_permit_users_uncoded$USER_ID ~ "Uncoded single-permit user",
                                           TRUE ~ identification_source)
         )
users_all_coded <- users_all_coded %>%
  mutate(is_3p = case_when(USER_ID %in% 
                             single_permit_users_uncoded$USER_ID ~ "n",
                           TRUE ~ is_3p),
         identification_source = case_when(USER_ID %in% 
                                             single_permit_users_uncoded$USER_ID ~ "Uncoded single-permit user",
                                           TRUE ~ identification_source)
         )

# drop standardized names for non-third parties (don't need them)
users_coded <- users_coded %>%
  mutate(standardized_name = case_when(is_3p != "y" ~ NA_character_,
                                       TRUE ~ standardized_name))
users_all_coded <- users_all_coded %>%
  mutate(standardized_name = case_when(is_3p != "y" ~ NA_character_,
                                       TRUE ~ standardized_name))

tab(users_coded, is_3p)

# create list of users coded by our NetDMR user classifications
if(!file.exists(file.path(
                     output_folder,
                     "netdmr_users_coded.csv"))) {
  print("Coded users list not found - creating it now.")
  if (!USE_CLEANED & !USE_REDONE) { # if we're using the OG UG labels
    write_csv(users_coded, file = file.path(output_folder,
                                       # we'll call it our "synthetic undergrad"
                                       "netdmr_users_coded_syntheticUG.csv"))
  } else {
    write_csv(users_coded, file = file.path( output_folder,
                                       "netdmr_users_coded.csv"))
  }
  
}


# 5) Find and save list of all the NetDMR permits that NEVER use a lab. --------

# create list of permits that we assume are first-party permits
if (!file.exists(file.path(output_folder,
                      "first_party_permits.csv"))) {
  print("First-party permit list not found - creating it now.")
  
  # get list of permits for which ALL users are first parties
  first_party_only_permits <- users_all_coded %>%
    group_by(PERMIT_CD) %>%
    filter(!any(is_3p %in% c("y", "f", "u", "uncoded"))) %>%
    distinct(PERMIT_CD)
  # get list of single-user permits where the single user isn't a third party
  # (or flagged)
  single_user_not3p_permits <- users_all_coded %>%
    group_by(PERMIT_CD) %>%
    mutate(n_users = n_distinct(USER_ID)) %>%
    ungroup() %>%
    filter(n_users == 1) %>%
    filter(!is_3p %in% c("y", "f")) %>%
    distinct(PERMIT_CD)
  # we'll assume these are all first-party permits (in cases where we don't have
  # NetDMR submission metadata to link users to submissions...for these permits,
  # we'll assume the submissions are first-party)
  first_party_permits <- distinct(bind_rows(first_party_only_permits,
                               single_user_not3p_permits))
  # write first-party permits dataframe to file
  write.csv(first_party_permits, file =file.path(output_folder,
                                             "first_party_permits.csv"))
}

if (!file.exists(file.path(output_folder,
                      "uncertain_permits.csv"))) {
  print("Uncertain permit list not found - creating it now.")

  # get list of permits for which any users are flagged/uncertain
  uncertain_permits <- users_all_coded %>%
    group_by(PERMIT_CD) %>%
    filter(any(is_3p %in% c("f", "u", "uncoded"))) %>%
    distinct(PERMIT_CD)
  # write first-party permits dataframe to file
  write.csv(uncertain_permits, file =file.path(output_folder,
                                             "uncertain_permits.csv"))
}

 print("Past this one 2")

# 6) Link saved & signed NetDMR users to NetDMR submissions. -------------------

# check number of NetDMR submissions with different saved and signed users
nrow(filter(submissions_metadata, DMR_SAVED_USER_ID != DMR_SIGNED_USER_ID)
     ) / nrow(submissions_metadata)

# make copy of users dataframe for labeling users who may have saved
# (if matched to DMR submissions, user data will already be ID'd as saver)
users_coded_saved <- users_coded %>%
  select(USER_ID, EMAIL_TXT, ORGANIZATION_TXT, n_permits, is_3p,
         standardized_name, identification_source) %>%
  rename(DMR_SAVED_USER_EMAIL = "EMAIL_TXT",
         DMR_SAVED_USER_ORGANIZATION_TXT = "ORGANIZATION_TXT",
         DMR_SAVED_USER_n_permits = "n_permits",
         DMR_SAVED_USER_is_3p = "is_3p",
         DMR_SAVED_USER_standardized_name = "standardized_name",
         DMR_SAVED_USER_identification_source = "identification_source")

# make copy of users dataframe for labeling users who may have signed
# (if matched to DMR submissions, user data will already be ID'd as signatory)
users_coded_signed <- users_coded %>%
  select(USER_ID, EMAIL_TXT, ORGANIZATION_TXT, n_permits, is_3p,
         standardized_name, identification_source) %>%
  rename(DMR_SIGNED_USER_EMAIL = "EMAIL_TXT",
         DMR_SIGNED_USER_ORGANIZATION_TXT = "ORGANIZATION_TXT",
         DMR_SIGNED_USER_n_permits = "n_permits",
         DMR_SIGNED_USER_is_3p = "is_3p",
         DMR_SIGNED_USER_standardized_name = "standardized_name",
         DMR_SIGNED_USER_identification_source = "identification_source")

# merge NetDMR user data & submission metadata to link users & submissions
submissions <- submissions_metadata %>%
  # add cols. for user data for saved/signed users
  left_join(users_coded_saved, by = c("DMR_SAVED_USER_ID" = "USER_ID")) %>%
  left_join(users_coded_signed, by = c("DMR_SIGNED_USER_ID" = "USER_ID")) %>%
  mutate(dmr_saved_email_domain = str_extract(DMR_SAVED_USER_EMAIL, "(?<=@).*"),
         dmr_signed_email_domain = str_extract(DMR_SIGNED_USER_EMAIL,
                                               "(?<=@).*")) %>%
  mutate(across(contains("DMR_SAVED") | contains("DMR_SIGNED"),
                ~str_to_lower(.x))) %>%
  mutate(across(contains("n_permits"),
                ~as.numeric(.x)))

# which submissions have different ORGANIZATION_TXTs for saved & signed users?
check_ORGTXT <- submissions %>%
  filter(DMR_SAVED_USER_ORGANIZATION_TXT != DMR_SIGNED_USER_ORGANIZATION_TXT)


# 7) Determine origin of each submission. --------------------------------------

submissions_coded <- submissions %>%
  mutate(
    submission_origin = case_when(
      # here, we give preference to lab identification (i.e., if either the
      # signatory or the saver is associated w/a lab, we associate the DMR
      # submission with a lab)
      DMR_SAVED_USER_is_3p == "y" | DMR_SIGNED_USER_is_3p == "y" ~ "Lab",
      TRUE ~ "Permittee"),
    lab_name = case_when(
      # NB: order is arbitrary here
      submission_origin == "Lab" & DMR_SAVED_USER_is_3p == "y" ~
        DMR_SAVED_USER_standardized_name,
      submission_origin == "Lab" & DMR_SIGNED_USER_is_3p == "y" ~
        DMR_SIGNED_USER_standardized_name),
    identification_source = case_when(
      # if either user was manually coded, call it a manually coded submission
      DMR_SAVED_USER_identification_source%>%str_detect('manually coded') |
        DMR_SIGNED_USER_identification_source%>%str_detect('manually coded') ~ "Manually coded at least one user",
      # if both users were uncoded single-permit users, submission is
      # categorized that way too
      (DMR_SAVED_USER_identification_source == "uncoded single-permit user" &
         DMR_SIGNED_USER_identification_source == "uncoded single-permit user") |
         (is.na(DMR_SAVED_USER_identification_source) & DMR_SIGNED_USER_identification_source == "uncoded single-permit user") |
         (DMR_SAVED_USER_identification_source == "uncoded single-permit user" & is.na(DMR_SIGNED_USER_identification_source)) ~ "Uncoded single-permit users"
      )
  )

tab(submissions_coded, submission_origin)

submissions_coded <- submissions_coded %>%
  select(-c(DMR_SAVED_USER_is_3p, DMR_SAVED_USER_standardized_name,
            DMR_SIGNED_USER_is_3p, DMR_SIGNED_USER_standardized_name))


# 8) Write dataframe of submissions with first-/third-party IDs to file. -------

# if third_party_dmr/processed/repeated_dmr_test/<state> doesn't exist, make it
if (dir.exists(file.path(output_folder, state)) == FALSE) {
  dir.create(file.path(file.path(output_folder, state)))
}
write_csv(submissions_coded,
          file = file.path(output_folder,state,
                      paste0(state, "_submissions_with_identification.csv")))
