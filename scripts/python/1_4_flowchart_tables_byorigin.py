from ast import Delete
from datetime import datetime
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('agg')
import matplotlib.pyplot as plt
import seaborn as sns
import  math, yaml, os, sys
from pathlib import Path
from sqlalchemy import create_engine, inspect
from sqlalchemy.types import NUMERIC, TEXT
#from KDEpy import FFTKDE
from argparse import ArgumentParser
import multiprocessing as mp
#import pygal
from plotly import graph_objects as go
import sshtunnel
sys.path.insert(0, "../scripts")
from utils import *
from tqdm import tqdm
import plotly
import plotly.express as px
from plotly.subplots import make_subplots

import time

def parse_config(config):
    global configs   

   # read in configured parameters
    with open(config, 'r') as file:
        configs = yaml.safe_load(file)

    global STATES        
    STATES = configs['states']


    # name of the table on the Postgres that stores the DMR values matrix
    global DMR_MATRIX_NAME
    DMR_MATRIX_NAME = configs['dmr_table_name']

    global start_date
    start_date = datetime.strptime(configs['start_date'], '%m-%d-%Y').date()
    global end_date
    end_date = datetime.strptime(configs['end_date'], '%m-%d-%Y').date()
    
    global thres 
    thres = configs['similarity_threshold']
    
    global num_unique
    num_unique = configs['num_unique']

    global min_parameters
    min_parameters = configs['min_parameters']

    global gini
    gini = configs['gini']
    
    global n_shared_params 
    n_shared_params = configs['min_shared_params']
    
    global pair_sample_rate 
    pair_sample_rate = configs['pair_sample_rate']

    global ROOT 
    ROOT = os.path.expanduser(Path(configs['project_directory']))  # expands '~' in path if necessary
    #NEED TO RESOLVE THIS SO THAT RESULTS DIRECTORY IS ARRANGED BY:
        # GINI-NUM_UNIQUE-THRESHOLD
    global SHARED
    SHARED = configs["shared_data_directory"]
    global OUT
    OUT = os.path.join(configs['output_directory'],f'results_origin_gini_{gini}_unique_{num_unique}_similarity_{thres}_pair_samplerate{pair_sample_rate}')
    if os.path.exists(OUT) == False:
        os.mkdir(OUT)
    global prop_shared_params
    prop_shared_params = configs['prop_shared_params']
    
    global sql_engines_count
    sql_engines_count  = 0

    global group_names
    group_names = ['group1_'+configs['group_results_name'], 'group2_'+configs['group_results_name'],'group3_'+configs['group_results_name'],'group5_'+configs['group_results_name'],]
    global comb_names
    comb_names = ['group1_'+configs['group_combs_name'], 'group2_'+configs['group_combs_name'],'group3_'+configs['group_combs_name'],'group5_' + configs['group_combs_name']]
    
    global uncertain_permits_file
    uncertain_permits_file = os.path.join(configs['output_directory'],configs['uncertain_permits_file'])


    
def count_detects(detected_repeated_orig):
   ###"dmr_value_nmbr","gini_index","num_distinct_values","nondetect"
    detected_repeated = detected_repeated_orig.copy()
   #drop the table to only have the values that staisfy the criteria
    detected_repeated = detected_repeated[(detected_repeated["dmr_value_nmbr"] > 0)\
            & (detected_repeated["dmr_value_nmbr"].isna()==False)\
            & (detected_repeated["gini_index"] <= gini)\
            & (detected_repeated["num_distinct_values"] > num_unique)\
            & (detected_repeated["nondetect"]==False)]
    
    #return the shape of detected values or return 0 if it did not obey the threshold
    return detected_repeated_orig.shape[0] if detected_repeated.shape[0] >= configs["min_detects"] else 0

def count_vals(detected_repeated_orig):
   ###"dmr_value_nmbr","gini_index","num_distinct_values","nondetect"
    detected_repeated = detected_repeated_orig.copy()
   #drop the table to only have the values that staisfy the criteria
    detected_repeated = detected_repeated[(detected_repeated["dmr_value_nmbr"] > 0)\
            & (detected_repeated["dmr_value_nmbr"].isna()==False)]
    return detected_repeated_orig.shape[0] if detected_repeated.shape[0] >= configs["min_values"] else 0


def parallelize_loop_origin(config,state,sem,origin):
    parse_config(config)
    if not os.path.exists(os.path.join(OUT,'examples', state)):
        os.makedirs(os.path.join(OUT,'examples', state))
    x = pd.DataFrame(columns = ["state",\
                                    "Overall DMR Values",\
                                    "Overall Permits",\
                                    "Overall Submissions",\
                                    
                                    "DMR Values w/out nodi code",\
                                    "Permits w/ parameters values w/out nodi code",\
                                    "Submissions w/ parameters values w/out nodi code",\

                                    "Non-NA DMR Values",\
                                    "Permits w/ parameters Non-NA values",\
                                    "Submissions w/ parameters Non-NA values",\
                                   
                                    "Positive DMR Values",\
                                    "Permits w/ parameters Positive values",\
                                    "Submissions w/ parameters Positive values",\
                                    
                                    "DMR Values w/ identification",\
                                    "Permits w/ identification",\
                                    "Submissions w/ identification",\
                                    
                                    "DMR Values w/ optional flag N",\
                                    "Permits w/ parameters optional flag N",\
                                    "Submissions w/ parameters optional flag N",\
                                    
                                    "DMR Values w/ limit type ENF",\
                                    "Permits w/ parameters limit type ENF",\
                                    "Submissions w/ parameters limit type ENF",\
                                    
                                    "DMR Values w/ limit value",\
                                    "Permits w/ parameters limit values",\
                                    "Submissions w/ parameters limit values",\
                                    
                                    "DMR Values w/ qualifer =",\
                                    "Permits w/ parameters qualifer =",\
                                    "Submissions w/ parameters qualifer =",\
                                    
                                    "DMR Values param hand filter",\
                                    "Permits w/ parameters passing param hand filter",\
                                    "Submissions w/ parameters passing param hand filter",\
                                    
                                    "DMR Values unit hand filter",\
                                    "Permits w/ parameters passing unit hand filter",\
                                    "Submissions w/ parameters passing unit hand filter",\

                                    "DMR Values w/ gini index <= "+str(gini),\
                                    "Permits w/ gini index <= "+str(gini),\
                                    "Submissions w/ gini index <= "+str(gini),\
                                    
                                    "DMR Values w/ distinct values > "+str(num_unique),\
                                    "Permits w/ parameter distinct values > "+str(num_unique),\
                                    "Submissions w/ parameter distinct values > "+str(num_unique),\
                                    
                                    "DMR Values w/out KY coal mines",\
                                    "Permits w/out KY coal mines",\
                                    "Submissions w/out KY coal mines",\
                                    
                                    "DMR Values one per series",\
                                    "Permits one per series",\
                                    "Submissions one per series",\
                                    
                                    f"DMR Values on DMRs w/ >={min_parameters} parameters",\
                                    f"Permits w/ DMRs w/ >={min_parameters} parameters ",\
                                    f"Submissions w/ >={min_parameters} parameters",\
                                    
                                    "DMR Matrix Values",\
                                    "DMR Matrix Permits",\
                                    "DMR Matrix Submissions"
                                    
                                    f"Pairs filtered to >={configs['min_shared_params']}: Values",\
                                    f"Pairs filtered to >={configs['min_shared_params']}: Permits",\
                                    f"Pairs filtered to >={configs['min_shared_params']}: Submissions"

                                    f"Pairs filtered to >={configs['prop_shared_params']}: Values",\
                                    f"Pairs filtered to >={configs['prop_shared_params']}: Permits",\
                                    f"Pairs filtered to >={configs['prop_shared_params']}: Submissions"

                                    "Final DMR Values",\
                                    "Final Permits",\
                                    "Final Submissions"
                                    ])
    
    col_unique = ["npdes_permit_id", "permit_state",
    "monitoring_period_end_date",
    "monitoring_location_code",
    "nmbr_of_report",
    # discharge point
    "perm_feature_nmbr", "perm_feature_type_code",
    # account for different versions of a DMR
    "nmbr_of_submission"]
    row = [state]
    ##ORIGINAL DMR FROM ICIS
    icis_dmr = pd.read_csv(os.path.join(SHARED,"Oct2023-ICIS-NPDES",state+"_ICIS-NPDES.csv"),low_memory=False).drop_duplicates()
    icis_dmr['monitoring_period_end_date'] = pd.to_datetime(icis_dmr['monitoring_period_end_date'], format="%Y-%m-%d %H:%M:%S", errors='coerce').dt.date
    icis_dmr['value_received_date'] = pd.to_datetime(icis_dmr['value_received_date'], format="%Y-%m-%d %H:%M:%S", errors='coerce').dt.date
    icis_dmr['dmr_submission_id'] = icis_dmr.groupby(col_unique, dropna=False).ngroup() + 1 #replicate dmr_submission_id from the R script
    icis_dmr['parameter_code'] = icis_dmr['parameter_code'].astype(str).str.pad(5,side='left', fillchar='0')
    icis_dmr['parameter_id'] = icis_dmr['parameter_code']+'.'+icis_dmr['value_type_code'].astype(str)+'.'+icis_dmr['statistical_base_code'].astype(str)
    icis_dmr['dmr_value_id'] = icis_dmr['dmr_submission_id'].astype(str)+','+icis_dmr['parameter_id']
    icis_dmr = icis_dmr[['npdes_permit_id', 'permit_state',
                        'perm_feature_nmbr',
                        'perm_feature_type_code',
                        'parameter_code', 'parameter_desc', 'value_type_code', 'dmr_value_nmbr',
                        'statistical_base_code','nmbr_of_submission', 'value_received_date',
                        'monitoring_period_end_date', 'monitoring_location_code', 'nmbr_of_report',
                        'limit_unit_desc','dmr_value_qualifier_code', 'limit_value_nmbr', 'nodi_code',
                        'optional_monitoring_flag', 'limit_type_code', 'limit_set_designator',
                        'dmr_submission_id', 'dmr_value_id', 'parameter_id']].drop_duplicates()
    #filter dms after our start date and before our end date:
    icis_dmr = icis_dmr[(icis_dmr['monitoring_period_end_date'] >= start_date) &
                            (icis_dmr['monitoring_period_end_date'] <= end_date)]
    row = row + [icis_dmr.shape[0],icis_dmr.drop_duplicates(["npdes_permit_id"]).shape[0],icis_dmr.drop_duplicates('dmr_submission_id').shape[0]]

    ##REPEATED VALUE DMRS tell us how many dmrs had an identification as a third or first party state
    submission_metadata = pd.read_csv(os.path.join(ROOT,configs['output_directory'], state,
                                    state+ "_submissions_with_identification.csv"))
        
    submission_metadata['MPED_DT'] = pd.to_datetime(submission_metadata['MPED_DT'], format="%d-%b-%y").dt.date
    submission_metadata['SUBMITTED_DT'] = pd.to_datetime(submission_metadata['SUBMITTED_DT'], format="%d-%b-%y").dt.date
    submission_metadata['netdmr_dummy'] = 1
        
    first_party_permits = pd.read_csv(os.path.join(ROOT,configs['output_directory'],
                                        "first_party_permits.csv"))
    first_party_permits['netdmr_1p_dummy'] =1

    
    uncertain_permits = pd.read_csv(uncertain_permits_file)

    gini_table = pd.read_csv(os.path.join(SHARED,"gini_calculation.csv"))

    values_of_submission_metadata_clean = icis_dmr.merge(gini_table, 
                        on=('parameter_code',"statistical_base_code","limit_unit_desc"), how='left') 

    submission_metadata_clean = submission_metadata.sort_values("lab_name", ascending=False)
    submission_metadata_clean = submission_metadata_clean.drop_duplicates(subset=submission_metadata_clean.columns.difference(['lab_name']))
    submission_metadata_clean = submission_metadata_clean[["PERMIT_CD", "SUBMITTED_DT",
                                            "MPED_DT", "FEATURE_TXT",
                                            "DESIGNATOR_TXT",
                                            "submission_origin",
                                            "lab_name",
                                            "identification_source",
                                            "netdmr_dummy"]].drop_duplicates()
    submission_metadata_clean = submission_metadata_clean.sort_values("lab_name", ascending=False).drop_duplicates(subset = ['PERMIT_CD', 'SUBMITTED_DT', 'MPED_DT', 'FEATURE_TXT', 'DESIGNATOR_TXT'])
    submission_metadata_clean = submission_metadata_clean.rename({ "PERMIT_CD": "npdes_permit_id",
                                                "SUBMITTED_DT": "value_received_date",
                                                "MPED_DT": "monitoring_period_end_date",
                                                "FEATURE_TXT": "perm_feature_nmbr",
                                                "DESIGNATOR_TXT": "limit_set_designator"}, axis = 1)
    matched_submission_metadata = values_of_submission_metadata_clean.merge(submission_metadata_clean,
                                            on = ["npdes_permit_id",
                                                "value_received_date",
                                                "monitoring_period_end_date",
                                                "perm_feature_nmbr",
                                            "limit_set_designator"], how='left')

    matched_submission_metadata = matched_submission_metadata.merge(first_party_permits.rename({"PERMIT_CD": "npdes_permit_id"}, axis=1), on ="npdes_permit_id", how="left")
    matched_submission_metadata_cleaned = matched_submission_metadata.copy()[[ 'npdes_permit_id', 'permit_state',
                                                                                'perm_feature_nmbr',
                                                                                'perm_feature_type_code',
                                                                                'parameter_code', 'parameter_desc', 'value_type_code', 'dmr_value_nmbr',
                                                                                'statistical_base_code',
                                                                                'nmbr_of_submission',
                                                                                'monitoring_period_end_date', 'monitoring_location_code', 'nmbr_of_report',
                                                                                'submission_origin',
                                                                                'lab_name',
                                                                                'identification_source', 'limit_unit_desc', 'nodi_code',
                                                                                'dmr_value_qualifier_code', 'limit_value_nmbr', 'optional_monitoring_flag', 'limit_type_code',
                                                                                'netdmr_dummy', 'netdmr_1p_dummy','gini_index','num_distinct_values',
                                                                                'dmr_submission_id', 'dmr_value_id', 'parameter_id']]
    matched_submission_metadata_cleaned['submission_origin'] = np.where(matched_submission_metadata_cleaned.groupby('dmr_submission_id')['submission_origin'].transform(lambda x: any(x == 'Lab')),
                                                                        "Lab", matched_submission_metadata_cleaned['submission_origin'])
    matched_submission_metadata_cleaned['lab_name'] = np.where(matched_submission_metadata_cleaned.groupby('dmr_submission_id')['submission_origin'].transform(lambda x: any(x == 'Lab')),
                                                                        matched_submission_metadata_cleaned.groupby('dmr_submission_id')['lab_name'].transform(lambda x: x.sort_values(na_position='last').iloc[0]), None)
    matched_submission_metadata_cleaned['identification_source'] = np.where(matched_submission_metadata_cleaned.groupby('dmr_submission_id')['identification_source'].transform(lambda x: any(x == 'Manually coded at least one user')),
                                                                        'Manually coded at least one user', matched_submission_metadata_cleaned['identification_source'])

    matched_submission_metadata_cleaned['submission_origin'] = ['Permittee' if x['netdmr_1p_dummy'] == 1 & pd.isna(x['submission_origin']) else x['submission_origin'] for i, x in matched_submission_metadata_cleaned.iterrows()]
    matched_submission_metadata_cleaned['identification_source'] = ['First-party-only NetDMR permit' if x['netdmr_1p_dummy'] == 1 & pd.isna(x['identification_source']) else x['identification_source'] for i, x in matched_submission_metadata_cleaned.iterrows()]
    del icis_dmr

    ### how many dmrs do not have nodi codes?
    non_nodi_dmrs = matched_submission_metadata_cleaned[pd.isna(matched_submission_metadata_cleaned['nodi_code'])]
    non_nodi_dmrs = non_nodi_dmrs.groupby('dmr_submission_id').filter(lambda x: len(x) >= 1)
    #write some examples that are filtered to disk
    if non_nodi_dmrs.drop_duplicates('dmr_submission_id').shape[0] < matched_submission_metadata_cleaned.drop_duplicates('dmr_submission_id').shape[0]:
        to_save = matched_submission_metadata_cleaned[(~matched_submission_metadata_cleaned['dmr_submission_id'].isin(non_nodi_dmrs['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #more_than_5_param_dmrs[more_than_5_param_dmrs['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'not_enough_non_nodi_values.csv'), index=False)
    row = row+[non_nodi_dmrs.shape[0], non_nodi_dmrs.drop_duplicates(["npdes_permit_id"]).shape[0], non_nodi_dmrs.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del matched_submission_metadata_cleaned

    ### how many DMRs have the right number of non-NA values?
    non_na_dmrs = non_nodi_dmrs[~pd.isna(non_nodi_dmrs['dmr_value_nmbr'])]
    non_na_dmrs = non_na_dmrs.groupby('dmr_submission_id').filter(lambda x: len(x) >= 1)
    #write some examples that are filtered to disk
    if non_na_dmrs.drop_duplicates('dmr_submission_id').shape[0] < non_nodi_dmrs.drop_duplicates('dmr_submission_id').shape[0]:
        to_save = non_nodi_dmrs[(~non_nodi_dmrs['dmr_submission_id'].isin(non_na_dmrs['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #non_nodi_dmrs[non_nodi_dmrs['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'not_enough_non_NA_values.csv'), index=False)
    row = row+[non_na_dmrs.shape[0], non_na_dmrs.drop_duplicates(["npdes_permit_id"]).shape[0], non_na_dmrs.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del non_nodi_dmrs

    ### how many dmrs are above 0?
    positive_dmrs = non_na_dmrs[non_na_dmrs['dmr_value_nmbr'] > 0]
    positive_dmrs = positive_dmrs.groupby('dmr_submission_id').filter(lambda x: len(x) >= 1)
    #write some examples that are filtered to disk
    if positive_dmrs.drop_duplicates('dmr_submission_id').shape[0] < non_na_dmrs.drop_duplicates('dmr_submission_id').shape[0]:
        to_save = non_na_dmrs[(~non_na_dmrs['dmr_submission_id'].isin(positive_dmrs['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #non_na_dmrs[non_na_dmrs['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'not_enough_positive_values.csv'), index=False)
    row = row+[positive_dmrs.shape[0], positive_dmrs.drop_duplicates(["npdes_permit_id"]).shape[0], positive_dmrs.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del non_na_dmrs

    #now how many have submission metadata?
    positive_dmrs = positive_dmrs[~pd.isna(positive_dmrs['submission_origin'])]
    positive_dmrs = positive_dmrs[~positive_dmrs['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD'])]
    #repeated_vals = pd.read_csv(os.path.join(ROOT,configs["output_directory"],state,state+"_values_for_full_repeated_dmr_test.csv"),low_memory=False,delimiter="\t", usecols=['npdes_permit_id', 'dmr_submission_id', 'parameter_id', 'submission_origin', 'nondetect', "gini_index","num_distinct_values"])
    print(f"{state} Original: {positive_dmrs.shape[0]}\n Non-Duplicated: {positive_dmrs.drop_duplicates().shape[0]} \n Percentage: {positive_dmrs.drop_duplicates().shape[0]/positive_dmrs.shape[0]} \n\n")
    repeated_vals = positive_dmrs
    if origin != 'Total':
        repeated_vals = repeated_vals[repeated_vals["submission_origin"]==origin].drop_duplicates()

    #repeated_vals = repeated_vals.merge(positive_dmrs, on=['npdes_permit_id', 'dmr_submission_id', 'parameter_id'], how='inner')
    row = row + [repeated_vals.shape[0], repeated_vals.drop_duplicates(["npdes_permit_id"]).shape[0], repeated_vals.drop_duplicates(["npdes_permit_id","dmr_submission_id"]).shape[0]]
    del positive_dmrs

    #Parameters with optional flag N
    repeated_vals_optional = repeated_vals[repeated_vals['optional_monitoring_flag'] == 'N']
    repeated_vals_optional = repeated_vals_optional.groupby('dmr_submission_id').filter(lambda x: len(x) >= 1)
    #write some examples that are filtered to disk
    if repeated_vals_optional.drop_duplicates('dmr_submission_id').shape[0] < repeated_vals.drop_duplicates('dmr_submission_id').shape[0]:
        to_save = repeated_vals[(~repeated_vals['dmr_submission_id'].isin(repeated_vals_optional['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #repeated_vals[repeated_vals['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'not_enough_optional_n.csv'), index=False)
    row = row+[repeated_vals_optional.shape[0],repeated_vals_optional.drop_duplicates(["npdes_permit_id"]).shape[0], repeated_vals_optional.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del repeated_vals

    #Parameters with limit type ENF
    repeated_vals_enf = repeated_vals_optional[repeated_vals_optional['limit_type_code'] == 'ENF']
    repeated_vals_enf = repeated_vals_enf.groupby('dmr_submission_id').filter(lambda x: len(x) >= 1)
    #write some examples that are filtered to disk
    if repeated_vals_enf.drop_duplicates('dmr_submission_id').shape[0] < repeated_vals_optional.drop_duplicates('dmr_submission_id').shape[0]:
        to_save = repeated_vals_optional[(~repeated_vals_optional['dmr_submission_id'].isin(repeated_vals_enf['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #repeated_vals_optional[repeated_vals_optional['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'not_enough_enf.csv'), index=False)
    row = row+[repeated_vals_enf.shape[0], repeated_vals_enf.drop_duplicates(["npdes_permit_id"]).shape[0], repeated_vals_enf.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del repeated_vals_optional

    #Parameters with non-NA limit values
    repeated_vals_w_limit = repeated_vals_enf[~pd.isna(repeated_vals_enf['limit_value_nmbr'])]
    repeated_vals_w_limit = repeated_vals_w_limit.groupby('dmr_submission_id').filter(lambda x: len(x) >= 1)
    #write some examples that are filtered to disk
    if repeated_vals_w_limit.drop_duplicates('dmr_submission_id').shape[0] < repeated_vals_enf.drop_duplicates('dmr_submission_id').shape[0]:
        to_save = repeated_vals_enf[(~repeated_vals_enf['dmr_submission_id'].isin(repeated_vals_w_limit['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #repeated_vals_enf[repeated_vals_enf['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'not_enough_enf.csv'), index=False)
    row = row+[repeated_vals_w_limit.shape[0], repeated_vals_w_limit.drop_duplicates(["npdes_permit_id"]).shape[0], repeated_vals_w_limit.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del repeated_vals_enf

    #parameters with qualifier =
    repeated_vals_equal = repeated_vals_w_limit[repeated_vals_w_limit['dmr_value_qualifier_code'] == '=']
    repeated_vals_equal = repeated_vals_equal.groupby('dmr_submission_id').filter(lambda x: len(x) >= 1)
    #write some examples that are filtered to disk
    if repeated_vals_equal.drop_duplicates('dmr_submission_id').shape[0] < repeated_vals_w_limit.drop_duplicates('dmr_submission_id').shape[0]:
        to_save = repeated_vals_w_limit[(~repeated_vals_w_limit['dmr_submission_id'].isin(repeated_vals_equal['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #repeated_vals_w_limit[repeated_vals_w_limit['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'not_enough_qualifier_equal.csv'), index=False)
    row = row+[repeated_vals_equal.shape[0], repeated_vals_equal.drop_duplicates(["npdes_permit_id"]).shape[0], repeated_vals_equal.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del repeated_vals_w_limit

    #Parameters passing parameter hand filter
    bad_null_limit_prop = pd.read_csv(os.path.join(SHARED,"excluded_params_high_null_limit_prop.csv"), delimiter=',')
    bad_param_codes = bad_null_limit_prop['parameter_code'].str.pad(5,side='left', fillchar='0')
    repeated_vals_equal['parameter_code'] = repeated_vals_equal['parameter_code'].astype(str).str.pad(5,side='left', fillchar='0')
    repeated_vals_param = repeated_vals_equal[~(repeated_vals_equal['parameter_code'].isin(bad_param_codes))]
    repeated_vals_param = repeated_vals_param.groupby('dmr_submission_id').filter(lambda x: len(x) >= 1)
    # #write some examples that are filtered to disk
    if repeated_vals_param.drop_duplicates('dmr_submission_id').shape[0] < repeated_vals_equal.drop_duplicates('dmr_submission_id').shape[0]:
        to_save = repeated_vals_equal[(~repeated_vals_equal['dmr_submission_id'].isin(repeated_vals_param['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #repeated_vals_equal[repeated_vals_equal['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'bad_parameter_codes.csv'), index=False)
    row = row+[repeated_vals_param.shape[0], repeated_vals_param.drop_duplicates(["npdes_permit_id"]).shape[0], repeated_vals_param.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del repeated_vals_equal

    # Parameters passing limit unit hand filter
    bad_limit_unit = pd.read_csv(os.path.join(SHARED,"filter-limit-unit-desc.csv"))['limit_unit_desc']
    repeated_vals_limit = repeated_vals_param[~(repeated_vals_param['limit_unit_desc'].isin(bad_limit_unit))]
    repeated_vals_limit = repeated_vals_limit.groupby('dmr_submission_id').filter(lambda x: len(x) >= 1)
    #write some examples that are filtered to disk
    if repeated_vals_limit.drop_duplicates('dmr_submission_id').shape[0] < repeated_vals_param.drop_duplicates('dmr_submission_id').shape[0]:
       to_save = repeated_vals_param[(~repeated_vals_param['dmr_submission_id'].isin(repeated_vals_limit['dmr_submission_id']))]['dmr_submission_id']
       to_save = to_save.sample(n=min(len(to_save), 10))
       #repeated_vals_param[repeated_vals_param['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'bad_limit_unit.csv'), index=False)
    row = row+[repeated_vals_limit.shape[0], repeated_vals_limit.drop_duplicates(["npdes_permit_id"]).shape[0], repeated_vals_limit.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del repeated_vals_param

    #Parameters with gini index <= 1
    repeated_vals_gini = repeated_vals_limit[repeated_vals_limit['gini_index'] <= gini]
    repeated_vals_gini = repeated_vals_gini.groupby('dmr_submission_id').filter(lambda x: len(x) >= 1)
    #write some examples that are filtered to disk
    if repeated_vals_gini.drop_duplicates('dmr_submission_id').shape[0] < repeated_vals_limit.drop_duplicates('dmr_submission_id').shape[0]:
        to_save = repeated_vals_limit[(~repeated_vals_limit['dmr_submission_id'].isin(repeated_vals_gini['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #repeated_vals_limit[repeated_vals_limit['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'gini_index_filter.csv'), index=False)
    row = row+[repeated_vals_gini.shape[0], repeated_vals_gini.drop_duplicates(["npdes_permit_id"]).shape[0], repeated_vals_gini.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del repeated_vals_limit
    #Parameters with distinct values >10
    repeated_vals_ndistinct = repeated_vals_gini[repeated_vals_gini['num_distinct_values'] > num_unique]
    repeated_vals_ndistinct = repeated_vals_ndistinct.groupby('dmr_submission_id').filter(lambda x: len(x) >= 1)
    #write some examples that are filtered to disk
    if repeated_vals_ndistinct.drop_duplicates('dmr_submission_id').shape[0] < repeated_vals_gini.drop_duplicates('dmr_submission_id').shape[0]:
        to_save = repeated_vals_gini[(~repeated_vals_gini['dmr_submission_id'].isin(repeated_vals_ndistinct['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #repeated_vals_gini[repeated_vals_gini['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'num_distinct_filter.csv'), index=False)
    row = row+[repeated_vals_ndistinct.shape[0], repeated_vals_ndistinct.drop_duplicates(["npdes_permit_id"]).shape[0], repeated_vals_ndistinct.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del repeated_vals_gini

    ##DROP VALUES FOR KY, doesnt seem like it gets triggered anymore
    if state == "KY": 
        repeated_vals_ky_coal = repeated_vals_ndistinct[repeated_vals_ndistinct["npdes_permit_id"].str.contains("KYGW4")==False]
        repeated_vals_ky_coal = repeated_vals_ky_coal[repeated_vals_ky_coal["npdes_permit_id"].str.contains("KYGE4")==False]
    else:
        repeated_vals_ky_coal = repeated_vals_ndistinct
    if repeated_vals_ky_coal.drop_duplicates('dmr_submission_id').shape[0] < repeated_vals_ndistinct.drop_duplicates('dmr_submission_id').shape[0]:
        to_save = repeated_vals_ndistinct[(~repeated_vals_ndistinct['dmr_submission_id'].isin(repeated_vals_ky_coal['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #repeated_vals_ndistinct[repeated_vals_ndistinct['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'ky_coal_mines.csv'), index=False)
    row = row+[repeated_vals_ky_coal.shape[0], repeated_vals_ky_coal.drop_duplicates(["npdes_permit_id"]).shape[0], repeated_vals_ky_coal.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del repeated_vals_ndistinct

    #Final Removal: any permit that submitted multiple DMRs for the same series for a period, we keep a random one
    repeated_vals_final = repeated_vals_ky_coal.groupby(['dmr_submission_id', 'parameter_id']).sample(n=1)
    repeated_vals_final = repeated_vals_final.groupby('dmr_submission_id').filter(lambda x: len(x) >= 1)
    if repeated_vals_final.drop_duplicates('dmr_submission_id').shape[0] < repeated_vals_ky_coal.drop_duplicates('dmr_submission_id').shape[0]:
        to_save = repeated_vals_ky_coal[(~repeated_vals_ky_coal['dmr_submission_id'].isin(repeated_vals_final['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #repeated_vals_ky_coal[repeated_vals_ky_coal['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'dedupe_rows.csv'), index=False)
    row = row+[repeated_vals_final.shape[0], repeated_vals_final.drop_duplicates(["npdes_permit_id"]).shape[0], repeated_vals_final.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del repeated_vals_ky_coal

    #how many DMRs have more than 5 parameters, NaN or not?
    more_than_5_param_dmrs = repeated_vals_final.groupby('dmr_submission_id').filter(lambda x: len(x) >= min_parameters)
    row = row+ [more_than_5_param_dmrs.shape[0]]
    #write some examples that are filtered to disk
    if more_than_5_param_dmrs.drop_duplicates('dmr_submission_id').shape[0] < repeated_vals_final.drop_duplicates('dmr_submission_id').shape[0]:
        to_save = repeated_vals_final[(~repeated_vals_final['dmr_submission_id'].isin(more_than_5_param_dmrs['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #repeated_vals_final[repeated_vals_final['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'not_enough_non_nodi_values.csv'), index=False)
    row = row+[more_than_5_param_dmrs.drop_duplicates(["npdes_permit_id"]).shape[0], more_than_5_param_dmrs.drop_duplicates(["dmr_submission_id"]).shape[0]]
    del repeated_vals_final

    ## NEED TO READ IN THE FINAL DMR FILE. These are the final DMRs that make it through.
    final_dmr = pd.read_csv(os.path.join(ROOT,configs["output_directory"],state,configs["dmr_matrix_fn"]), low_memory=False)
    final_dmr = final_dmr[~final_dmr['NPDES_PERMIT_ID'].isin(uncertain_permits['PERMIT_CD'])]

    final_dmr = final_dmr.sort_values(['dmr_submission_id', 'identification_source'],
                                    ascending= True, na_position='last')\
                        .drop_duplicates('dmr_submission_id', keep='first')
    if origin != 'Total':
        final_dmr = final_dmr[final_dmr['submission_origin']==origin]
    if final_dmr.shape[0] < more_than_5_param_dmrs.drop_duplicates(["dmr_submission_id"]).shape[0]:
        to_save = more_than_5_param_dmrs[(~more_than_5_param_dmrs['dmr_submission_id'].isin(final_dmr['dmr_submission_id']))]['dmr_submission_id']
        to_save = to_save.sample(n=min(len(to_save), 10))
        #repeated_vals_final[repeated_vals_final['dmr_submission_id'].isin(to_save)].to_csv(os.path.join(OUT, 'examples', state, 'final_filter.csv'), index=False)
    row = row + [sum(final_dmr['n_value_params']),\
                    final_dmr.drop_duplicates("NPDES_PERMIT_ID").shape[0],final_dmr.shape[0]]
    #repeated_vals_final.to_csv(os.path.join(ROOT,configs["output_directory"],state, origin+'_dmr_values_w_metadata_python_version.csv'), index=False)
    del more_than_5_param_dmrs
    del final_dmr
    from urllib.parse import quote_plus

    with open(configs['database_config'], 'r') as f:
        db_params = yaml.safe_load(f)

    engine = create_engine("postgresql+psycopg2://{sql_user}:{sql_pass}@0.0.0.0:{local_port}/{dbname}?sslmode=allow".format(
        sql_user=db_params['user'],
        sql_pass=quote_plus(db_params['pass']),
        local_port=db_params['local_port'],
        dbname=db_params['db']
    ))
    first_pair_filtered_dmr_matrix = pd.read_sql(f"""
                                with g1 as (
                                        select rowid as rowid
                                        from group1_{configs['group_results_name']} res
                                        left join group1_{configs['group_mped_diff']} diff on res.combid=diff.combid
                                        where (diff.same_period = 1 or diff.one_period = 1) 
                                            and res.n_shared_params >= {configs['min_shared_params']} 
                                        union
                                        select similar_rowid as rowid
                                        from group1_{configs['group_results_name']} res
                                        left join group1_{configs['group_mped_diff']} diff on res.combid=diff.combid
                                        where (diff.same_period = 1 or diff.one_period = 1) 
                                            and res.n_shared_params >= {configs['min_shared_params']} 
                                        ),
                                        g2 as (
                                        select rowid as rowid
                                        from group2_{configs['group_results_name']} res
                                        left join group2_{configs['group_mped_diff']} diff on res.combid=diff.combid
                                        where (diff.same_period = 1 or diff.one_period = 1) 
                                            and res.n_shared_params >= {configs['min_shared_params']} 
                                        union
                                        select similar_rowid as rowid
                                        from group2_{configs['group_results_name']} res
                                        left join group2_{configs['group_mped_diff']} diff on res.combid=diff.combid
                                        where (diff.same_period = 1 or diff.one_period = 1) 
                                            and res.n_shared_params >= {configs['min_shared_params']} 
                                        )
                                    select *
                                from {configs['dmr_table_name']} d
                                left join g1 on d.rowid=g1.rowid
                                left join g2 on d.rowid=g2.rowid
                                where
                                (g1.rowid is not null or 
                                g2.rowid is not null)
                                """,
                                con=engine
                                )
    first_pair_filtered_dmr_matrix = first_pair_filtered_dmr_matrix[~first_pair_filtered_dmr_matrix['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD'])]

    if origin != 'Total':
        first_pair_filtered_dmr_matrix = first_pair_filtered_dmr_matrix[first_pair_filtered_dmr_matrix['submission_origin']==origin]

    row = row + [sum(first_pair_filtered_dmr_matrix['n_value_params']),\
                    first_pair_filtered_dmr_matrix.drop_duplicates("npdes_permit_id").shape[0],first_pair_filtered_dmr_matrix.shape[0]]

    pair_filtered_dmr_matrix = pd.read_sql(f"""
                                with g1 as (
                                        select rowid as rowid
                                        from group1_{configs['group_results_name']} res
                                        left join group1_{configs['group_mped_diff']} diff on res.combid=diff.combid
                                        where (diff.same_period = 1 or diff.one_period = 1) 
                                            and res.n_shared_params >= {configs['min_shared_params']} 
                                            and res.prop_params_shared >= {configs['prop_shared_params']} 
                                        union
                                        select similar_rowid as rowid
                                        from group1_{configs['group_results_name']} res
                                        left join group1_{configs['group_mped_diff']} diff on res.combid=diff.combid
                                        where (diff.same_period = 1 or diff.one_period = 1) 
                                            and res.n_shared_params >= {configs['min_shared_params']} 
                                            and res.prop_params_shared >= {configs['prop_shared_params']} 
                                        ),
                                        g2 as (
                                        select rowid as rowid
                                        from group2_{configs['group_results_name']} res
                                        left join group2_{configs['group_mped_diff']} diff on res.combid=diff.combid
                                        where (diff.same_period = 1 or diff.one_period = 1) 
                                            and res.n_shared_params >= {configs['min_shared_params']} 
                                            and res.prop_params_shared >= {configs['prop_shared_params']} 
                                        union
                                        select similar_rowid as rowid
                                        from group2_{configs['group_results_name']} res
                                        left join group2_{configs['group_mped_diff']} diff on res.combid=diff.combid
                                        where (diff.same_period = 1 or diff.one_period = 1) 
                                            and res.n_shared_params >= {configs['min_shared_params']} 
                                            and res.prop_params_shared >= {configs['prop_shared_params']} 
                                        )
                                    select *
                                from {configs['dmr_table_name']} d
                                left join g1 on d.rowid=g1.rowid
                                left join g2 on d.rowid=g2.rowid
                                where
                                (g1.rowid is not null or 
                                g2.rowid is not null)
                                """,
                                con=engine
                                )
    pair_filtered_dmr_matrix = pair_filtered_dmr_matrix[~pair_filtered_dmr_matrix['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD'])]

    if origin != 'Total':
        pair_filtered_dmr_matrix = pair_filtered_dmr_matrix[pair_filtered_dmr_matrix['submission_origin']==origin]

    row = row + [sum(pair_filtered_dmr_matrix['n_value_params']),\
                    pair_filtered_dmr_matrix.drop_duplicates("npdes_permit_id").shape[0],pair_filtered_dmr_matrix.shape[0]]

    if os.path.exists(os.path.join(OUT,state)) == False:
        os.mkdir(os.path.join(OUT,state))
    x.loc[x.shape[0]] = row
    datax = x.squeeze(axis=0)


    ### DO IT FOR EACH PERMIT
    col_2 = [y for y in x.columns.tolist() if "Permits" in y]
    data_dmrs = dict(number=datax[col_2].tolist(),  stage = col_2)
    fig2 = px.funnel(data_dmrs, x = "number", y = "stage")
    fig2.write_image(os.path.join(OUT,state,f"data_permit_funnel_{origin}_min_params_{min_parameters}.pdf"))

    ### DO IT FOR EACH PERMIT
    col_3 = [y for y in x.columns.tolist() if "Submissions" in y]
    data_dmrs = dict(number=datax[col_3].tolist(),  stage = col_3)  
    fig3 = px.funnel(data_dmrs, x = "number", y = "stage")
    fig3.write_image(os.path.join(OUT,state,f"data_dmr_permit_funnel_{origin}_min_params_{min_parameters}.pdf"))
    print("RETURNING ROW")
    row = [origin] + row
    return row

#def state_statistics(state):

if  __name__ == '__main__':
    start = datetime.now()
    
    parser = ArgumentParser()

    parser.add_argument('config_file', default=None)
    args = parser.parse_args()
    parse_config(args.config_file)
    print(DMR_MATRIX_NAME)

    with open(configs['database_config'], 'r') as f:
        db_params = yaml.safe_load(f)
    if db_params.get('use_tunnel'):
        tunnel = sshtunnel.SSHTunnelForwarder(db_params['ssh_host'],
                    ssh_username=db_params['ssh_user'],
                    ssh_password=db_params['ssh_pass'],
                    remote_bind_address = (db_params['host'], db_params['port']),
                    local_bind_address=('localhost', db_params['local_port']),
                    ssh_port = db_params['ssh_port']
                )
        tunnel.start()
    tunnel = sshtunnel

    data1 = pd.DataFrame(columns = ["submission_origin",
                                    "state",\
                                    "Overall DMR Values",\
                                    "Overall Permits",\
                                    "Overall Submissions",\
                                    
                                    "DMR Values w/out nodi code",\
                                    "Permits w/ parameters values w/out nodi code",\
                                    "Submissions w/ parameters values w/out nodi code",\

                                    "Non-NA DMR Values",\
                                    "Permits w/ parameters Non-NA values",\
                                    "Submissions w/ parameters Non-NA values",\
                                   
                                    "Positive DMR Values",\
                                    "Permits w/ parameters Positive values",\
                                    "Submissions w/ parameters Positive values",\
                                    
                                    "DMR Values w/ identification",\
                                    "Permits w/ identification",\
                                    "Submissions w/ identification",\
                                    
                                    "DMR Values w/ optional flag N",\
                                    "Permits w/ parameters optional flag N",\
                                    "Submissions w/ parameters optional flag N",\
                                    
                                    "DMR Values w/ limit type ENF",\
                                    "Permits w/ parameters limit type ENF",\
                                    "Submissions w/ parameters limit type ENF",\
                                    
                                    "DMR Values w/ limit value",\
                                    "Permits w/ parameters limit values",\
                                    "Submissions w/ parameters limit values",\
                                    
                                    "DMR Values w/ qualifer =",\
                                    "Permits w/ parameters qualifer =",\
                                    "Submissions w/ parameters qualifer =",\
                                    
                                    "DMR Values param hand filter",\
                                    "Permits w/ parameters passing param hand filter",\
                                    "Submissions w/ parameters passing param hand filter",\
                                    
                                    "DMR Values unit hand filter",\
                                    "Permits w/ parameters passing unit hand filter",\
                                    "Submissions w/ parameters passing unit hand filter",\

                                    "DMR Values w/ gini index <= "+str(gini),\
                                    "Permits w/ gini index <= "+str(gini),\
                                    "Submissions w/ gini index <= "+str(gini),\
                                    
                                    "DMR Values w/ distinct values > "+str(num_unique),\
                                    "Permits w/ parameter distinct values > "+str(num_unique),\
                                    "Submissions w/ parameter distinct values > "+str(num_unique),\
                                    
                                    "DMR Values w/out KY coal mines",\
                                    "Permits w/out KY coal mines",\
                                    "Submissions w/out KY coal mines",\
                                    
                                    "DMR Values one per series",\
                                    "Permits one per series",\
                                    "Submissions one per series",\
                                    
                                    f"DMR Values on DMRs w/ >={min_parameters} parameters",\
                                    f"Permits w/ DMRs w/ >={min_parameters} parameters ",\
                                    f"Submissions w/ >={min_parameters} parameters",\
                                    
                                    "DMR Matrix Values",\
                                    "DMR Matrix Permits",\
                                    "DMR Matrix Submissions"
                                    
                                    f"Pairs filtered to >={configs['min_shared_params']}: Values",\
                                    f"Pairs filtered to >={configs['min_shared_params']}: Permits",\
                                    f"Pairs filtered to >={configs['min_shared_params']}: Submissions"

                                    f"Pairs filtered to >={configs['prop_shared_params']}: Values",\
                                    f"Pairs filtered to >={configs['prop_shared_params']}: Permits",\
                                    f"Pairs filtered to >={configs['prop_shared_params']}: Submissions"

                                    "Final DMR Values",\
                                    "Final Permits",\
                                    "Final Submissions"
                                    ])
    data2= data1.copy()
    data3 = data1.copy()
    pl = mp.Pool(5)
    #STATES = ["HI","DC"]
    
    manager = mp.Manager()
    sem = manager.Semaphore(15)

    #STATES = ["NY"]
    ##DO IT FOR PERMITTEES ONLY
    items = [(args.config_file, state,sem,"Permittee") for state in STATES]
    for row in pl.starmap(parallelize_loop_origin,items):
        data1.loc[data1.shape[0]] = row
    
    x1 = data1.sum()
    x1["state"] = "Total"
    data1.loc[data1.shape[0]] = x1
    data1.to_csv(os.path.join(OUT,f"DMR_FUNNEL_DATA_PERMITTE_min_params_{min_parameters}.csv"))
    

    ##DO IT FOR LABS ONLY
    items = [(args.config_file, state,sem,"Lab") for state in STATES]
    for row in pl.starmap(parallelize_loop_origin,items):
        data2.loc[data2.shape[0]] = row
    
    x2 = data2.sum()
    x2["state"] = "Total"
    data2.loc[data2.shape[0]] = x2
    data2.to_csv(os.path.join(OUT,f"DMR_FUNNEL_DATA_LABS_min_params_{min_parameters}.csv"))
    #pdb.set_trace()

    ##output for total of both groups:
    items = [(args.config_file, state,sem,"Total") for state in STATES]
    for row in pl.starmap(parallelize_loop_origin,items):
        data3.loc[data3.shape[0]] = row
    
    x3 = data3.sum()
    x3["state"] = "Total"
    data3.loc[data3.shape[0]] = x3
    data3.to_csv(os.path.join(OUT,f"DMR_FUNNEL_DATA_TOTAL_min_params_{min_parameters}.csv"))

    ### DO IT FOR EACH PERMIT
    col_2a =  [y for y in data1.columns.tolist() if ("Permits" in y and "group" not in y and ("Overall" in y or f">={min_parameters} parameters" in y
                                                    or "Non-NA" in y or "nodi" in y or "Positive" in y))]
    permits0 = []
    for permit_num in x1[col_2a].tolist():
        digits = int(math.log10(permit_num))+1 
        permits0.append(round(permit_num,-(digits-3)))

    df_pre_metadata = pd.DataFrame(dict(number = permits0, stage=col_2a))
    fig = px.funnel(df_pre_metadata, x='number', y='stage') 
    fig.write_image(os.path.join(OUT,f"data_permit_funnel_before_identification_min_params_{min_parameters}.pdf"))

    col_2 = [y for y in data1.columns.tolist() if (("Permits" in y and "group" not in y and "Overall" not in y and f">={min_parameters} parameters" not in y
                                                    and "Non-NA" not in y and "nodi" not in y and "Positive" not in y))]
    permits1 = []
    ## convert both to 
    for permit_num in x1[col_2].tolist():
        digits = int(math.log10(permit_num+1))+1
        permits1.append(round(permit_num,-(digits-3)))

    df_permittee = pd.DataFrame(dict(number = permits1, stage=col_2))
    df_permittee['origin'] = 'Permittee'
    
    permits2 = []
    for permit_num in x2[col_2].tolist():
        digits = int(math.log10(permit_num+1))+1
        permits2.append(round(permit_num,-(digits-3)))
    df_labs = pd.DataFrame(dict(number = permits2, stage=col_2))
    df_labs["origin"] = "Lab"
    df = pd.concat([df_permittee, df_labs], axis=0)
    fig = px.funnel(df, x='number', y='stage', color='origin') 
    fig.write_image(os.path.join(OUT,f"data_permit_funnel_stacked_min_params_{min_parameters}.pdf"))

    ### DO IT FOR EACH DMR SUBMISSION
    col_3a =  [y for y in data1.columns.tolist() if ("Submissions" in y and "group" not in y and ("Overall" in y or f">={min_parameters} parameters" in y
                                                    or "Non-NA" in y or "nodi" in y or "Positive" in y))]
    nums = []
    for permit_num in x1[col_3a].tolist():
        #adding 1 to our logged numbers to avoid math errors
        digits = int(math.log10(permit_num+1))+1
        nums.append(round(permit_num,-(digits-3)))

    df_pre_metadata = pd.DataFrame(dict(number = nums, stage=col_3a))
    fig = px.funnel(df_pre_metadata, x='number', y='stage') 
    fig.write_image(os.path.join(OUT,f"data_submissions_funnel_before_identification_min_params_{min_parameters}.pdf"))
    col_3 = [y for y in data1.columns.tolist() if ("Submissions" in y and "group" not in y and "Overall" not in y and f">={min_parameters} parameters" not in y
                                                    and "Non-NA" not in y and "nodi" not in y and "Positive" not in y)]
    nums = []
    for permits in x1[col_3].tolist():
        digits = int(math.log10(permits+1))+1
        nums.append(round(permits,-(digits-3)))
    df_permittee = pd.DataFrame(dict(number = nums, stage=col_3))
    df_permittee['origin'] = 'Permittee'

    nums = []
    for permits in x2[col_3].tolist():
        digits = int(math.log10(permits+1))+1
        nums.append(round(permits,-(digits-3)))
    df_labs = pd.DataFrame(dict(number = nums, stage=col_3))
    df_labs['origin'] = 'Lab'
    
    df = pd.concat([df_permittee, df_labs], axis=0)
    fig = px.funnel(df, x='number', y='stage', color='origin') 
    fig.write_image(os.path.join(OUT,f"data_dmrs_funnel_stacked_min_params_{min_parameters}.pdf"))

    ### DO IT FOR EACH Parameter
    col_4a =  [y for y in data1.columns.tolist() if ("Values" in y and "group" not in y and ("Overall" in y or f">={min_parameters} parameters" in y
                                                    or "Non-NA" in y or "nodi" in y or "Positive" in y))]
    nums = []
    for permit_num in x1[col_4a].tolist():
        digits = int(math.log10(permit_num+1))+1
        nums.append(round(permit_num,-(digits-3)))

    df_pre_metadata = pd.DataFrame(dict(number = nums, stage=col_4a))
    fig = px.funnel(df_pre_metadata, x='number', y='stage') 
    fig.write_image(os.path.join(OUT,f"data_parameters_funnel_before_identification_min_params_{min_parameters}.pdf"))
    col_4 = [y for y in data1.columns.tolist() if ("Values" in y and "group" not in y and "Overall" not in y and f">={min_parameters} parameters" not in y
                                                    and "Non-NA" not in y and "nodi" not in y and "Positive" not in y)]
    nums = []
    for permits in x1[col_4].tolist():
        digits = int(math.log10(permits+1))+1
        nums.append(round(permits,-(digits-3)))
    df_permittee = pd.DataFrame(dict(number = nums, stage=col_4))
    df_permittee['origin'] = 'Permittee'

    nums = []
    for permits in x2[col_4].tolist():
        digits = int(math.log10(permits+1))+1
        nums.append(round(permits,-(digits-3)))
    df_labs = pd.DataFrame(dict(number = nums, stage=col_4))
    df_labs['origin'] = 'Lab'
    
    df = pd.concat([df_permittee, df_labs], axis=0)
    fig = px.funnel(df, x='number', y='stage', color='origin') 
    fig.write_image(os.path.join(OUT,f"data_parameters_funnel_stacked_min_params_{min_parameters}.pdf"))
    
    sys.exit(0)

    fig3b = go.Figure(go.Funnel(
    y = col_3,
    x = data_dmrs["number"],
    textinfo = "value+percent initial",
    ))
    fig3b.write_image(os.path.join(OUT,f"data_dmr_permit_funnel_min_params_{min_parameters}.pdf"))
    
    fig3b1 =  make_subplots(rows=2,cols=2, start_cell="top-left")
    cols = [col_3[-1],"Submissions group 2 combination","Submissions group 2 results"]
    x2 = x.rename({cols[1]:"DMR combinations",cols[2]:"DMR results"})
    val = x2[cols[0]]
    x2[cols[0]] = round(val,-1*(int((math.log10(val))+1)-3))
    x2["DMR combinations"] = round(val,-1*(int((math.log10(val))+1)-3))
    val = x2["DMR combinations"]
    x2["DMR combinations"] = round(val,-1*(int((math.log10(val))+1)-3))
    val = x2["DMR results"]
    x2["DMR results"] = round(val,-1*(int((math.log10(val))+1)-3))

    cols = [col_3[-1],"DMR combinations","DMR results"]
    fig3b1.add_trace(go.Funnel(
    name = 'Same Lab Same Permit',
    orientation = "h",
    y = cols,
    x = x2[cols],
    #textposition = "inside",
    textinfo = "value+percent initial"),    row = 2, col = 1)
   
    cols = [col_3[-1],"Submissions group 3 combination","Submissions group 3 results"]
    x2 = x.rename({cols[1]:"DMR combinations",cols[2]:"DMR results"})
    val = x2[cols[0]]
    x2[cols[0]] = round(val,-1*(int((math.log10(val))+1)-3))
    val = x2["DMR combinations"]
    x2["DMR combinations"] = round(val,-1*(int((math.log10(val))+1)-3))
    val = x2["DMR results"]
    x2["DMR results"] = round(val,-1*(int((math.log10(val))+1)-3))

    cols = [col_3[-1],"DMR combinations","DMR results"]
    fig3b1.add_trace(go.Funnel(
    name = 'Same Lab Different Permit',
    orientation = "h",
    y = [""," ","   "],
    x = x2[cols],
    ##textposition = "inside",
    textinfo = "value+percent initial"),
    row = 2, 
    col = 2
    )




    #fig3b2 = go.Figure()
    cols = [col_3[-1],"Submissions group 1 combination","Submissions group 1 results"]
    x2 = x.rename({cols[1]:"DMR combinations",cols[2]:"DMR results"})
    
    val = x2[cols[0]]
    x2[cols[0]] = round(val,-1*(int((math.log10(val))+1)-3))
    val = x2["DMR combinations"]
    x2["DMR combinations"] = round(val,-1*(int((math.log10(val))+1)-3))
    val = x2["DMR results"]
    x2["DMR results"] = round(val,-1*(int((math.log10(val))+1)-3))

    cols = [col_3[-1],"DMR combinations","DMR results"]
    fig3b1.add_trace(go.Funnel(
    name = 'No Lab Same Permit',
    orientation = "h",
    y = cols,
    x = x2[cols],
    #textposition = "inside",
    textinfo = "value+percent initial"),
    row = 1,
    col = 1,
    )
    #fig3b2.write_image(os.path.join(OUT,"data_dmr_permit_nolab.pdf"))

    #fig3b4 = go.Figure()
    cols = [col_3[-1],"Submissions group 4 combination","Submissions group 4 results"]
    x2 = x.rename({cols[1]:"DMR combinations",cols[2]:"DMR results"})
    
    val = x2[cols[0]]
    x2[cols[0]] = round(val,-1*(int((math.log10(val))+1)-3))
    val = x2["DMR combinations"]
    x2["DMR combinations"] = round(val,-1*(int((math.log10(val))+1)-3))
    val = x2["DMR results"]
    x2["DMR results"] = round(val,-1*(int((math.log10(val))+1)-3))

    cols = [col_3[-1],"DMR combinations","DMR results"]
    fig3b1.add_trace(go.Funnel(
    name = 'Placebo',
    orientation = "h",
    y = [""," ","   "],
    x = x2[cols],
    #textposition = "inside",
    textinfo = "value+percent initial"),
    row = 1,
    col=2,
    )

    fig3b1.write_image(os.path.join(OUT,f"data_dmrs_pannel_min_params_{min_parameters}.pdf"))


    ### REDO TO GET RID OF POTENTIAL ERROR
    fig2b.write_image(os.path.join(OUT,f"data_permit_funnel_min_params_{min_parameters}.pdf"))
    fig2b1.write_image(os.path.join(OUT,f"data_permit_funnel_pannel_min_params_{min_parameters}.pdf"))



    fig3b.write_image(os.path.join(OUT,f"data_dmr_permit_funnel_min_params_{min_parameters}.pdf"))
    fig3b1.write_image(os.path.join(OUT,f"data_dmrs_pannel_min_params_{min_parameters}.pdf"))

    tunnel.close()

        
