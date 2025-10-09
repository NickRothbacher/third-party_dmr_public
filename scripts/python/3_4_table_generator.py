"""
This file calculates the duplication rates for each group.
"""


from datetime import datetime
import os
import numpy as np
import pandas as pd
import sys
from argparse import ArgumentParser

from pathlib import Path
import yaml
from utils import *
def parse_config(config):
    
    # read in configured parameters
    with open(config, 'r') as file:
        configs = yaml.safe_load(file)

    global STATES        
    STATES = configs['states']


    # name of the table on the Postgres that stores the DMR values matrix
    global DMR_MATRIX_NAME
    DMR_MATRIX_NAME = configs['dmr_table_name']

    # these combinations tables must exist on the Postgres server
    G1_COMBS = 'group1_'+configs['group_combs_name']
    G2_COMBS = 'group2_'+configs['group_combs_name']
    G3_COMBS = 'group3_'+configs['group_combs_name']
    global combs_dict
    combs_dict = {'group1':G1_COMBS,'group2':G2_COMBS,'group3':G3_COMBS}

    # these results tables must exist on the Postgres server
    G1_RESULTS = 'group1_'+configs['group_results_name']
    G2_RESULTS = 'group2_'+configs['group_results_name']
    G3_RESULTS = 'group3_'+configs['group_results_name']

    global results_dict 
    results_dict = {'group1':G1_RESULTS,'group2':G2_RESULTS,'group3':G3_RESULTS}

    
    global thres 
    thres = configs['similarity_threshold']
    
    global num_unique
    num_unique = configs['num_unique']
    
    global gini
    gini = configs['gini']
    
    global n_shared_params 
    n_shared_params = configs['min_shared_params']
    
    global pair_sample_rate 
    pair_sample_rate = configs['pair_sample_rate']
    
    global consecutive_periods
    consecutive_periods = configs['consecutive_periods']
    
    global remove_internal_features
    remove_internal_features = configs['remove_internal_features']

    global ROOT 
    ROOT = os.path.expanduser(Path(configs['project_directory']))  # expands '~' in path if necessary
    #NEED TO RESOLVE THIS SO THAT RESULTS DIRECTORY IS ARRANGED BY:
        # GINI-NUM_UNIQUE-THRESHOLD
    global OUT
    OUT = os.path.join(configs['output_directory'],f'results_gini_{gini}_unique_{num_unique}_similarity_{thres}_pair_samplerate{pair_sample_rate}_cons_periods_{consecutive_periods}_remove_internal_{remove_internal_features}')
   
#STRATIFY = True

def generate_table(file):
    df = pd.DataFrame(columns=['group','Duplicates','n_samples','Duplication_Rate','Permits'])
    dupe_rates_df = pd.read_csv(os.path.join(OUT,file),low_memory=False)
 
    #For each unique group in dupe rates file
    for i,group in enumerate(dupe_rates_df['group'].drop_duplicates()):
        df_filtered = dupe_rates_df[dupe_rates_df['group']==group]
        df.at[i,'group'] = group 
        df.at[i,'Duplicates']       = df_filtered['n_dups'].sum()
        df.at[i,'Permits']          = df_filtered['npdes_permit_id'].drop_duplicates().shape[0]
        df.at[i,'n_samples']        = df_filtered['n_samples'].sum()
        df.at[i,'Duplication_Rate'] = df.at[i,'Duplicates']/df.at[i,'n_samples'] * 1000

    df.to_csv(os.path.join(OUT,"Results_table.csv"),index=False)
    print(df)

    return 0

if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('config_file', default=None)
    args = parser.parse_args()
    parse_config(args.config_file)
    file = 'dupe_rates.csv'
    answer = generate_table(file)
