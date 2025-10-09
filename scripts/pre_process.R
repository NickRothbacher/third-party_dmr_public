
################################################################################
# Runs the portion of the pipeline that pre-processes data and constructs the
# DMR matrix. Parameters for the run are set in 'config.yml' (the
# configuration file).
#
# This script:
#   - sets up the project environment,
#   - standardizes the file structures and directories to run the pipeline,
#   - and runs the pipeline to construct the DMR matrix for selected states.
#
# Inputs:
#   - config.yml
#
# Sources the following scripts:
#   - scripts/0_1_lab_identification.R
#   - scripts/1_1_preprocessing_for_DMR_matrix.R
#   - scripts/1_2_DMR_matrix.R
#
# Yields:
#   - DMR matrices for every state listed in 'config.yml'
#
# Author(s): Vicente Guerra, Nic Rothbacher, Maggie Hilderbran
#
# TO DO:
#   - 
#
################################################################################

# 0) Set up the pipeline. ------------------------------------------------------
# load packages
if(!require(pacman)){
  install.packages("pacman",  repos='http://cran.us.r-project.org')
}
args = commandArgs(trailingOnly=TRUE)
print("USAGE: configfile(relative to directory of this file) state_name(optional,would run only that state)")
print(args)
if(length(args) != 1){
  stop("One argument must be supplied (config file).yml", call.=FALSE)
}else{
  configs = args[1]
}

library(pacman)
packages <- c("dplyr",
              "doParallel",
              "foreach",
              "dbplyr",
              "purrr",
              "stringr",
              "tidyr",
              "readr",
              "readxl",
              "lubridate",
              "here", 
              "utils", 
              "yaml",
              "renv", 
              "profvis", 
              "vroom", 
              "data.table", 
              "dtplyr", 
              "DBI", 
              "tabulator", 
              "openxlsx", 
              "janitor", 
              "bazar", 
              "tibble",
              "tidyfast")
p_load(packages,install=T,
       character.only = TRUE)

# read in configuration file (system-/user-specific) & set pipeline parameters
config <- read_yaml(configs)
# set working directory
setwd(config$project_directory)

time_period_start <- as.Date(config$start_date,format="%m-%d-%Y")

# point to location of shared raw/interim data
shared_data_directory <- file.path(config$shared_data_directory)

#output for repeated dmr tests
output_folder <- file.path(config$output_directory)

# list of states to include in pipeline run
states <- config$states

print("CREATING DMR MATRICES FOR")
print(states)

#parameters for study start and stop dates
start_date <- mdy(config$start_date)
end_date <- mdy(config$end_date)

# Maximum Gini Threshold
gini_thres <- config$gini

# Minimum Number of unique values per parameter.
num_unique_thres <- config$num_unique

# states whose metadata is in the Other_states subdirectory within
# EPA_netdmr_metadata directory in shared data directory (b/c they're 'small
# states' without much metadata, so the files are combined)
other_states <- c('AK', 'CT', 'DC', 'HI', 'ID', 'ME', 'MT', 'NE', 'NH', 'NM',
                  'OR', 'PR', 'RI', 'SD', 'UT')

# 2) Standardize directory structure to run pipeline for selected states. ------

if (dir.exists(here("processed")) == FALSE) {
  dir.create(here("processed"))
}

if (dir.exists("data") == FALSE) {
  dir.create(here("data"))
} 

# 3) Construct the DMR matrices for all selected states. -----------------------
timer_begin <- Sys.time()
# loop pipeline over all selected states
for (state in states) {
  # identify first and third parties
  # (identification is done using emails, domains and organization names)
  state = state
  print(paste0("Starting 0_1. for ", state))
  source("scripts/R/0_1_lab_identification.R",local=TRUE) 
  # merge submissions data (NetDMR) with parameter values (ICIS-NPDES)
  print(paste0("Starting 1_1 for ", state))
  source("scripts/R/1_1_preprocessing_for_DMR_matrix.R",local=TRUE)

  rm(list=setdiff(ls(), c("state","states", "other_states","config", "output_folder", "time_period_start", 'start_date',
			                  'end_date', "shared_data_directory","timer_begin", "gini_thres", "num_unique_thres")))


  # create the DMR matrix: permit x DMR submission level
  print(paste0("Starting 1_2 for ", state," for gini ",gini_thres," and number unique threshold ",num_unique_thres))
  source("scripts/R/1_2_DMR_matrix.R",local=TRUE)
  #source("scripts/1_2_DMR_matrix_oldnum.R",local=TRUE)

  
  # remove every unnecessary object before running the next state
  rm(list=setdiff(ls(), c("state","states", "other_states","config", "output_folder", "time_period_start",'start_date',
			                  'end_date', "shared_data_directory","timer_begin", "gini_thres", "num_unique_thres")))
  gc()
}

End <- Sys.time()
print(End-timer_begin)

