################################################################################
# Calculates the similarity scores for a specified sample of DMR pairs.
#
# Uses the SQL backend, which creates the pairs and assigns them a random index;
# we use those to ensure we're pulling the correct sample of pairs. This script
# also relies on the concept of test "groups," which are different ways to
# compare DMRs. Group 1 is DMRs from the same permit, Group 2 is DMRs from the
# same lab and same permit, and Group 3 is DMRs from the same lab but different
# permits. Group 4 is the unstratified placebo (different-permit combinations),
# and Group 5 is the stratified placebo (different-permit combinations,
# w/stratification of permits).
#
# To run this script, you must run 2_1_create_dmr_matrix_database.sql,
# 2_2a_create_combinations_matrix_123.sql,
# 2_2b_create_combinations_matrix_45.sql,
# and 2_2c_create_combinations_matrix_45.py. You must also set the environment
# variables postgres_user & postgres_pass with your database username &
# password.
#
# Inputs:
#   - 
#
# Outputs:
#   - 
#
# Updates:
#   - 
#
# Author(s): Nic Rothbacher, Ghazi Randhawa, Maggie Hilderbran
#
# TO DO:
#   - Update docstring w/new file names
#
################################################################################
import multiprocessing as mp
from datetime import datetime
from tqdm import tqdm
from itertools import repeat
import os
import numpy as np
import pandas as pd
import yaml
from pathlib import Path
import sys
import time
from sqlalchemy import create_engine, inspect
import ohio.ext.pandas  # allows fast writing to Postgres from pandas
import time
sys.path.insert(0, "../scripts")  # needed to import utils
from utils import *
from argparse import ArgumentParser
from sqlalchemy import create_engine, text
from sqlalchemy.types import NUMERIC, TEXT


#READ SIZE, tuning this can help reduce memory overhead
CHUNKSIZE =  250000

# -----------------------------------------------------------------------------

def load_data(engine, combs_table, res_table, dmr_matrix_table, sample_range, group, results_save_columns):
    """Reads selected pairs from DMR pairs database, then merges in the values
    and other DMR information.
    """
    min_combid = int(sample_range[0])
    max_combid = int(sample_range[1])
    sql = """WITH d1 as (SELECT * FROM {0} WHERE combid > '{1}' and combid <= '{2}')""".format(combs_table,min_combid,max_combid)
    join_sql = """
                SELECT d1.combid,
                d1.rowid,
                d1.submission_origin, 
                d1.lab_name, 
                d1.PERMIT_STATE,
                d1.NPDES_PERMIT_ID,
                d1.similar_rowid,
                d1.similar_submission_origin,
                d1.similar_lab_name,
                d1.similar_PERMIT_STATE,
                d1.similar_NPDES_PERMIT_ID,
                d2.MONITORING_PERIOD_END_DATE, 
                d2.MONITORING_LOCATION_CODE,
                d2.PERM_FEATURE_NMBR, 
                d2.PERM_FEATURE_TYPE_CODE, 
                d2.NMBR_OF_SUBMISSION,
                d2.NMBR_OF_REPORT,
                d2.required_params,
                d2.reported_params,
                d2.DMR_data, 
                d2.n_NA_params,
                d2.n_params,
                d2.n_value_params, 
                d2.ttl_n_digits,
                d2.individual_permit_flag,
                d2.general_permit_flag,
                d2.wastewater_permit_flag,
                d2.stormwater_permit_flag,
                d2.major_permit_flag,
                d2.individual_or_general_permit_var,
                d2.wastewater_or_stormwater_permit_var,
                d3.similar_MONITORING_PERIOD_END_DATE, 
                d3.similar_MONITORING_LOCATION_CODE,
                d3.similar_PERM_FEATURE_NMBR, 
                d3.similar_PERM_FEATURE_TYPE_CODE, 
                d3.similar_NMBR_OF_SUBMISSION,
                d3.similar_NMBR_OF_REPORT,
                d3.similar_required_params,
                d3.similar_reported_params,
                d3.similar_DMR_data, 
                d3.similar_n_NA_params,
                d3.similar_n_params,
                d3.similar_n_value_params, 
                d3.similar_ttl_n_digits,
                d3.similar_ndividual_permit_flag,
                d3.similar_general_permit_flag,
                d3.similar_wastewater_permit_flag,
                d3.similar_stormwater_permit_flag,
                d3.similar_major_permit_flag,
                d3.similar_individual_or_general_permit_var,
                d3.similar_wastewater_or_stormwater_permit_var 
                FROM d1 INNER JOIN {0} d2 ON d1.rowid = d2.rowid INNER JOIN similar_{0} d3 ON d1.similar_rowid = d3.similar_rowid""".format(dmr_matrix_table)
    
    dataframes = []
    shape = 0
    time.sleep(np.random.randint(0,10))
    df = pd.read_sql(sql+join_sql, con=engine)
    if df.shape[0] <1: return df.shape
    df['dmr_dict'] = construct_dmr_dicts(df['required_params'], df['dmr_data'])
    df['similar_dmr_dict'] = construct_dmr_dicts(df['similar_required_params'], df['similar_dmr_data'])
  
    filtered_df = run_sim_calcs(df)
    shape += filtered_df.shape[0]
    if group == 'group1':
        filtered_df['group'] = 'Same permit'
    elif group == 'group2':
        filtered_df['group'] = 'Same permit same lab'
    elif group == 'group2a':
        filtered_df['group'] = 'Same permit different source'
    elif group == 'group3':
        filtered_df['group'] = 'Diff permit same lab'
    elif group == 'group4':
        filtered_df['group'] = 'Placebo unstratified'
    elif group == 'group5':
        filtered_df['group'] = 'Placebo stratified'
    del df
    if filtered_df.shape[0] > 0 :
            # save select columns to Postgres table
        filtered_df[results_save_columns].pg_copy_to(res_table, engine, index=False, if_exists='append')

    return shape




# -----------------------------------------------------------------------------
def do_similar_calrowise(config, group, comb_table, res_table, max_combid,process_id,N_PROCS):
    # these columns will be saved to the results table (must be present in the results table)
    s = datetime.now()
    #find the maximum combid and the minimum comb id that is valid for this calculation
    minimum_combid = int(process_id * max_combid/N_PROCS)
    maximum_combid = int((process_id + 1)  * max_combid/N_PROCS) 
    
    #print(f"Starting {process_id} with {minimum_combid} and {maximum_combid}")
    results_save_columns = ['combid',
                            'rowid',
                            'similar_rowid',
                            'npdes_permit_id',
                            'similar_npdes_permit_id',
                            'permit_state',
                            'lab_name',
                            'similar_lab_name',
                            'n_shared_params',
                            'max_n_relevant_chars',
                            'dist',
                            'min_n_na_params',
                            'min_n_value_params',
                            'max_n_value_params',
                            'similarity',
                            'prop_params_shared']

    # create connection to the database
    engine, lcr_tunnel = db_connect(config)

    total_results = load_data(engine, comb_table, res_table,
                               config['dmr_table_name'], [minimum_combid,maximum_combid], group,results_save_columns)

    
    if total_results == -1: 
        print(f"problem process is {process_id} {group} error: code{total_results}")
    
    #print(f"Ending {group} for process {process_id} with {total_results} rows between {minimum_combid} {maximum_combid} the server in time {datetime.now()-s}")
    engine.dispose()
    if not lcr_tunnel is None:
        lcr_tunnel.close()

    return total_results

'''
This function finds the maximum combid number(which is equivalent to the number of rows) for each of the given tables
#Confirmed this is outputting correctly
'''

def find_max_combids(config):
    sizes = {}
    engine, lcr_tunnel = db_connect(config)
    for group in combs_dict.keys():
        sql = """SELECT MAX(combid) FROM {0} """.format(combs_dict[group])
        if group == 'group2':
            sql = """SELECT MAX(combid) FROM {0} WHERE submission_origin = 'Lab' AND similar_submission_origin = 'Lab' AND lab_name = similar_lab_name""".format(combs_dict[group])
        x   =  pd.read_sql(sql, con=engine).loc[0]
        sizes[group] = x[0]
    engine.dispose()
    if not lcr_tunnel is None:
        lcr_tunnel.close()
    return sizes

# -----------------------------------------------------------------------------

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
    G2a_COMBS = 'group2a_'+configs['group_combs_name']

    G3_COMBS = 'group3_'+configs['group_combs_name']
    
    global combs_dict
    combs_dict = {'group1':G1_COMBS,'group2':G2_COMBS, 
                  'group2a': G2a_COMBS, 'group3':G3_COMBS}#,'group5':G5_COMBS}
    #combs_dict = {'group1':G1_COMBS}

    # these results tables must exist on the Postgres server
    G1_RESULTS = 'group1_'+configs['group_results_name']
    G2_RESULTS = 'group2_'+configs['group_results_name']
    G2a_RESULTS = 'group2a_'+configs['group_results_name']

    G3_RESULTS = 'group3_'+configs['group_results_name']
    global results_dict 
    results_dict = {'group1':G1_RESULTS,'group2':G2_RESULTS,
                    'group2a':G2a_RESULTS,'group3':G3_RESULTS}#,'group5':G5_RESULTS}
    #results_dict = {'group1':G1_RESULTS}

    global mped_diffs_dict
    mped_diffs_dict = {'group1':'group1_'+configs['group_mped_diff'],
                       'group2':'group2_'+configs['group_mped_diff'],
                       'group2a':'group2a_'+configs['group_mped_diff'],
                       'group3':'group3_'+configs['group_mped_diff'],}
                       #'group5':'group5_'+configs['group_mped_diff']}

    global group_res
    group_res = configs['group_res_sql']
    global mped_sqls
    mped_sqls = configs['mped_diff_sql']
    return configs

def create_tables(config):
    engine, lcr_tunnel = db_connect(config)
    dbapi_conn = engine.connect()
    with open(group_res) as f:
        res_sql = f.read().split(';')[:-1]
    group1_results_table_name = results_dict['group1']
    group2_results_table_name = results_dict['group2']
    group3_results_table_name = results_dict['group3']
    group2a_results_table_name = results_dict['group2a']

    group1_combs_table_name = combs_dict['group1']
    group2_combs_table_name = combs_dict['group2']
    group3_combs_table_name = combs_dict['group3']
    group2a_combs_table_name = combs_dict['group2a']

    with dbapi_conn.begin():
        for sql in res_sql:
            dbapi_conn.execute(text(sql.format(**locals())))
    engine.dispose()
    if not lcr_tunnel is None:
        lcr_tunnel.close()
    return None

def create_mped_diff_tables(config):
    engine, lcr_tunnel = db_connect(config)
    dbapi_conn = engine.connect()

    with open(mped_sqls) as f:
        sqls = f.read().split(';')[:-1]
    with dbapi_conn.begin():
        for sql in sqls:
            for grp in results_dict.keys():
                sql_params = {
                    'working_schema': 'public',
                    'results_table': results_dict[grp],
                    'mped_diff_table': mped_diffs_dict[grp],
                    'dmr_table_name': DMR_MATRIX_NAME
                }
                dbapi_conn.execute(text(sql.format(**sql_params)))
    engine.dispose()
    if not lcr_tunnel is None:
        lcr_tunnel.close()

    return None

if __name__ == '__main__':
    print('Calculating similarity scores...')
    parser = ArgumentParser()

    parser.add_argument('config_file', default=None)
    args = parser.parse_args()
    config = parse_config(args.config_file)
    print(results_dict)
    print(combs_dict)
    print(DMR_MATRIX_NAME)

    GROUPS = list(combs_dict.keys())
    s = datetime.now()
    #Find the maximum number of combinations in each of the 5 groups 
    max_comb_ids =  find_max_combids(config)
    group_faults = {}
    #create_tables(config)
    GROUPS = ['group2a']
    for group in GROUPS:
        #if "group1" not in group: continue
        if pd.isna(max_comb_ids[group]):
            print(f"Skipping {group} as there are no combinations")
            continue
        N_PROCS = max(int(max_comb_ids[group]/CHUNKSIZE),1)
        process_id = list(range(N_PROCS))
        print("Number of PROCS:",N_PROCS)   
        p = mp.Pool(max(int(mp.cpu_count()/2),1))
        s = datetime.now()
        print(max_comb_ids[group])
        #Divide the array into a certain number of arrays
        print(f'Starting the similarity scores for the table {combs_dict[group]} and storing to {results_dict[group]}')
        counts = []
        faulting_processes = [i for i,count in enumerate(counts) if count < 0]
       
        print(f"Rows at the end were {sum(count for count in counts if count >= 0)} for {group} with max_combid {max_comb_ids[group]}")
        #if False:
         #   p.starmap_async(do_similar_calrowise,zip(repeat(group),repeat(max_comb_ids[group]),process_id,repeat(N_PROCS)))
          #  timex = 60 * 60
           # time.sleep(timex)
            #p.terminate()
    
        p.starmap(do_similar_calrowise,zip(repeat(config),repeat(group), repeat(combs_dict[group]),
                                           repeat(results_dict[group]),repeat(max_comb_ids[group]),
                                           process_id, repeat(N_PROCS)))
        p.close()
        print(f'{group} is done in {datetime.now()-s}')
        
        group_faults[group] = faulting_processes
        
    
    print(f"DONE in {datetime.now()-s}")
    print(f"Faults occured in the following processes {group_faults}")
    print('Making monitoring period differences tables')
    create_mped_diff_tables(config)
    print('Done.')

