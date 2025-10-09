
from ast import Delete
from datetime import datetime
import os
import numpy as np
import pandas as pd
import sys
import matplotlib
matplotlib.use('agg')
import matplotlib.pyplot as plt
import seaborn as sns
import tqdm
import yaml
from pathlib import Path
from sqlalchemy import create_engine, inspect
from sqlalchemy.types import NUMERIC, TEXT
from KDEpy import FFTKDE
from argparse import ArgumentParser

#import sshtunnel
sys.path.insert(0, "../scripts")
from utils import *

def n_dups_cal(x):
    #print(thres)
    return (x>=thres).sum()


def figname_generator_thresh(figurename,n_params):
    return f"{figurename}_{thres}.png"

def figname_generator_(figurename,n_params):
    return f"{figurename}_{thres}_{n_params}.png"

#print(figname_generator_("", 2))

"""
Inputs: data about similarity scores, entity(Permit, or Lab), and group of combinations
Output: returns the number of duplications per Entity for the given group
"""
def get_dupe_rate(df, entity, group,thres):
    dup_rate = df[df['group'] == group].groupby(entity)['similarity'].agg([('n_samples',"count"),
                                                                           ('n_dups',n_dups_cal)]).reset_index()   
    dup_rate['dup_rate'] = (
        1000*dup_rate['n_dups'] / dup_rate['n_samples']).replace(np.inf, 0)
    dup_rate['group'] = group
    dup_rate['thres'] = thres

    return dup_rate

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
    G4_COMBS = 'group4_'+configs['group_combs_name']
    G5_COMBS = 'group5_'+configs['group_combs_name']
    global combs_dict
    combs_dict = {'group1':G1_COMBS,'group2':G2_COMBS,'group2a':G2a_COMBS,
                  'group3':G3_COMBS,'group4':G4_COMBS,'group5':G5_COMBS}

    # these results tables must exist on the Postgres server
    G1_RESULTS = 'group1_'+configs['group_results_name']
    G2_RESULTS = 'group2_'+configs['group_results_name']
    G2a_RESULTS = 'group2a_'+configs['group_results_name']

    G3_RESULTS = 'group3_'+configs['group_results_name']
    G4_RESULTS = 'group4_'+configs['group_results_name']
    G5_RESULTS = 'group5_'+configs['group_results_name']
    global results_dict 
    results_dict = {'group1':G1_RESULTS,'group2':G2_RESULTS, 'group2a': G2a_RESULTS,
                    'group3':G3_RESULTS,'group4':G4_RESULTS,'group5':G5_RESULTS}

    # these results tables must exist on the Postgres server
    G1_mped_diff = 'group1_'+configs['group_mped_diff']
    G2_mped_diff = 'group2_'+configs['group_mped_diff']
    G2a_mped_diff = 'group2a_'+configs['group_mped_diff']
    G3_mped_diff = 'group3_'+configs['group_mped_diff']
    G4_mped_diff = 'group4_'+configs['group_mped_diff']
    G5_mped_diff = 'group5_'+configs['group_mped_diff']
    global mped_diff_dict 
    mped_diff_dict = {'group1':G1_mped_diff,'group2':G2_mped_diff,'group2a':G2a_mped_diff,
                      'group3':G3_mped_diff,'group4':G4_mped_diff,'group5':G5_mped_diff}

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
   
    global prop_shared_params
    prop_shared_params = configs['prop_shared_params']
    
    global uncertain_permits_file
    uncertain_permits_file = os.path.join(configs['output_directory'],configs['uncertain_permits_file'])
    
    return configs
if  __name__ == '__main__':
    start = datetime.now()
    
    parser = ArgumentParser()

    parser.add_argument('config_file', default=None)
    args = parser.parse_args()
    config = parse_config(args.config_file)
    print(results_dict)
    print(combs_dict)
    print(DMR_MATRIX_NAME)

    uncertain_permits = pd.read_csv(uncertain_permits_file)
    print("Loading data")
    GROUPS = combs_dict.keys()
  
    #make a postgres+pyscopg2 engine
    engine, lcr_tunnel = db_connect(config)
    pair_dfs = []
    dupe_rates_df = []
    #STATES = ["AK"]
    for state in tqdm.tqdm(STATES):
        print(f"STARTING {state}")
        #DO FIRST GROUP
        if consecutive_periods:
            sql = """
                WITH 
                g2_permits AS (
                select distinct npdes_permit_id 
                from {5})
                    SELECT g1.npdes_permit_id, g1.similar_npdes_permit_id, g1.lab_name,
                            g1.similarity,g1.permit_state, g1.n_shared_params, g1.max_n_value_params  
                    FROM {0} g1
                    LEFT JOIN {1} USING(combid)
                    left join g2_permits g2 on g2.npdes_permit_id = g1.npdes_permit_id
                    WHERE 
                    permit_state = '{2}' and 
                    n_shared_params >= {3} and
                    prop_params_shared >= {4} and
                    (same_period = 1 or one_period = 1)
                    and g2.npdes_permit_id is null
                """.format(results_dict['group1'], mped_diff_dict['group1'], 
                           state, n_shared_params, prop_shared_params, results_dict['group2'])
        else:
            sql = "SELECT * FROM {0} WHERE permit_state = '{1}' and n_shared_params >= {2} and prop_params_shared >= {3}".format(results_dict['group1'],state, n_shared_params, prop_shared_params)
        df = pd.read_sql(sql, con=engine)
        df = df[(~df['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))&(~df['similar_npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))]
        df['state'] = state
        df['group'] = 'Same permit'
        pair_dfs.append(df[['similarity','group','state', 'n_shared_params', 'max_n_value_params']].sample(frac=pair_sample_rate))
        for thres in [0.9,0.95,1]:
            dup_rate = get_dupe_rate(df, 'npdes_permit_id', 'Same permit',thres)
            dupe_rates_df.append(dup_rate)
        
        #DO SECOND GROUP
        if consecutive_periods:
            sql = """WITH 
            g1_permits AS (
            select distinct npdes_permit_id 
            from {5})
                    SELECT g2.npdes_permit_id, g2.similar_npdes_permit_id, g2.lab_name,
                            g2.similarity,g2.permit_state, g2.n_shared_params, g2.max_n_value_params
                    FROM {0} g2
                    LEFT JOIN {1} USING(combid)
                    left join g1_permits g1 on g2.npdes_permit_id = g1.npdes_permit_id
                    WHERE 
                    g2.permit_state = '{2}' and 
                    g2.n_shared_params >= {3} and
                    g2.prop_params_shared >= {4} and
                    (same_period = 1 or one_period = 1)
                    and g1.npdes_permit_id is null
                """.format(results_dict['group2'], mped_diff_dict['group2'], 
                           state, n_shared_params, prop_shared_params, results_dict['group1'])
        else:
            sql = "SELECT * FROM {0} WHERE permit_state = '{1}' and n_shared_params >= {2} and prop_params_shared >= {3}".format(results_dict['group2'],state, n_shared_params, prop_shared_params)        
        df = pd.read_sql(sql, con=engine)
        df = df[(~df['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))&(~df['similar_npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))]
        df['group'] = 'Same lab same permit'
        df['state'] = state
        pair_dfs.append(df[['similarity','group','state', 'n_shared_params', 'max_n_value_params']].sample(frac=pair_sample_rate))

        for thres in [0.9,0.95,1]:
            dup_rate = get_dupe_rate(df, ['lab_name', 'npdes_permit_id'], 'Same lab same permit',thres)
            dupe_rates_df.append(dup_rate)

        ##mixed source group:
        if consecutive_periods:
            sql = """
                WITH 
                g2_permits AS (
                select distinct npdes_permit_id 
                from {5})
                    SELECT g1.npdes_permit_id, g1.similar_npdes_permit_id, g1.lab_name,
                            g1.similarity,g1.permit_state, g1.n_shared_params, g1.max_n_value_params  
                    FROM {0} g1
                    LEFT JOIN {1} USING(combid)
                    left join g2_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
                    WHERE 
                    permit_state = '{2}' and 
                    n_shared_params >= {3} and
                    prop_params_shared >= {4} and
                    (same_period = 1 or one_period = 1)
                    and g2.npdes_permit_id is not null
                """.format(results_dict['group1'], mped_diff_dict['group1'], 
                           state, n_shared_params, prop_shared_params, results_dict['group2'])
        else:
            sql = "SELECT * FROM {0} WHERE permit_state = '{1}' and n_shared_params >= {2} and prop_params_shared >= {3}".format(results_dict['group1'],state, n_shared_params, prop_shared_params)
        df = pd.read_sql(sql, con=engine)
        df = df[(~df['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))&(~df['similar_npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))]
        df['state'] = state
        df['group'] = 'Same permit no lab (mixed permits)'
        pair_dfs.append(df[['similarity','group','state', 'n_shared_params', 'max_n_value_params']].sample(frac=pair_sample_rate))
        for thres in [0.9,0.95,1]:
            dup_rate = get_dupe_rate(df, 'npdes_permit_id', 'Same permit no lab (mixed permits)',thres)
            dupe_rates_df.append(dup_rate)
        if consecutive_periods:
            sql = """WITH 
                    g1_permits AS (
                    select distinct npdes_permit_id 
                    from {5})
                    SELECT g2.npdes_permit_id, g2.similar_npdes_permit_id, g2.lab_name,
                            g2.similarity,g2.permit_state, g2.n_shared_params, g2.max_n_value_params 
                    FROM {0} g2
                    LEFT JOIN {1} USING(combid)
                    left join g1_permits g1 on g2.npdes_permit_id = g1.npdes_permit_id
                    WHERE 
                    g2.permit_state = '{2}' and 
                    g2.n_shared_params >= {3} and
                    g2.prop_params_shared >= {4} and
                    (same_period = 1 or one_period = 1)
                    and g1.npdes_permit_id is not null
                """.format(results_dict['group2'], mped_diff_dict['group2'], 
                           state, n_shared_params, prop_shared_params, results_dict['group1'])
        else:
            sql = "SELECT * FROM {0} WHERE permit_state = '{1}' and n_shared_params >= {2} and prop_params_shared >= {3}".format(results_dict['group2'],state, n_shared_params, prop_shared_params)        
        df = pd.read_sql(sql, con=engine)
        df = df[(~df['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))&(~df['similar_npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))]
        df['group'] = 'Same permit same lab (mixed permits)'
        df['state'] = state
        pair_dfs.append(df[['similarity','group','state', 'n_shared_params', 'max_n_value_params']].sample(frac=pair_sample_rate))

        for thres in [0.9,0.95,1]:
            dup_rate = get_dupe_rate(df, ['lab_name', 'npdes_permit_id'], 'Same permit same lab (mixed permits)',thres)
            dupe_rates_df.append(dup_rate)
        #DO THIRD GROUP
        if consecutive_periods:
            sql = """
                    SELECT * FROM {0} 
                    LEFT JOIN {1} USING(combid)
                    WHERE 
                    permit_state = '{2}' and 
                    n_shared_params >= {3} and
                    prop_params_shared >= {4} and
                    (same_period = 1 or one_period = 1)
                """.format(results_dict['group3'], mped_diff_dict['group3'], 
                           state, n_shared_params, prop_shared_params)
        else:
            sql = "SELECT * FROM {0} WHERE permit_state = '{1}' and n_shared_params >= {2} and prop_params_shared >= {3}".format(results_dict['group3'],state, n_shared_params, prop_shared_params)                
        df = pd.read_sql(sql, con=engine)
        df = df[(~df['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))&(~df['similar_npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))]

        df['state'] = state
        df['group'] = 'Same lab diff permit'
        pair_dfs.append(df[['similarity','group','state', 'n_shared_params', 'max_n_value_params']].sample(frac=pair_sample_rate))
        for thres in [0.9,0.95,1]:
            dup_rate = get_dupe_rate(df, ['lab_name', 'npdes_permit_id'], 'Same lab diff permit',thres)
            dupe_rates_df.append(dup_rate)
        #DO Same permit different source
        if consecutive_periods:
            sql = """
                    SELECT * FROM {0} 
                    LEFT JOIN {1} USING(combid)
                    WHERE 
                    permit_state = '{2}' and 
                    n_shared_params >= {3} and
                    prop_params_shared >= {4} and
                    (same_period = 1 or one_period = 1)
                """.format(results_dict['group2a'], mped_diff_dict['group2a'], 
                           state, n_shared_params, prop_shared_params)
        else:
            sql = "SELECT * FROM {0} WHERE permit_state = '{1}' and n_shared_params >= {2} and prop_params_shared >= {3}".format(results_dict['group2a'],state, n_shared_params, prop_shared_params)                
        df = pd.read_sql(sql, con=engine)
        df = df[(~df['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))&(~df['similar_npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))]

        df['state'] = state
        df['group'] = 'Same permit different source'
        pair_dfs.append(df[['similarity','group','state', 'n_shared_params', 'max_n_value_params']].sample(frac=pair_sample_rate))
        for thres in [0.9,0.95,1]:
            dup_rate = get_dupe_rate(df, ['npdes_permit_id'], 'Same permit different source',thres)
            dupe_rates_df.append(dup_rate)

    result_df = pd.concat(pair_dfs, ignore_index=True)
    dupe_rates_df = pd.concat(dupe_rates_df, ignore_index=True)
    ### FIND OUT HOW THE Number of Duplications are CHANGING ACROSS GROUP
    unique_vals = dupe_rates_df.drop_duplicates("group").reset_index()
    unique_vals = unique_vals[["group","n_samples"]]

    unique_vals["n_labs"] = 0

    unique_vals["0.9_n_dups"] = 0
    unique_vals["0.9_dup_rate"] = 0.0
    unique_vals["0.95_dup_permits"] = 0.0
    unique_vals["0.9_total_permits"] = 0.0
    unique_vals["0.9_unique_labs"] = np.nan
    unique_vals["0.9_unique_labs_percent"] = np.nan


    unique_vals["0.95_n_dups"] = 0
    unique_vals["0.95_dup_rate"] = 0.0
    unique_vals["0.95_dup_permits"] = 0.0
    unique_vals["0.95_total_permits"] = 0.0
    unique_vals["0.95_unique_labs"] = np.nan
    unique_vals["0.95_unique_labs_percent"] = np.nan


    unique_vals["1_n_dups"] = 0
    unique_vals["1_dup_rate"] = 0.0
    unique_vals["1_dup_permits"] = 0.0
    unique_vals["1_total_permits"] = 0.0
    unique_vals["1_unique_labs"] = np.nan
    unique_vals["1_unique_labs_percent"] = np.nan

    unique_labs_g1 = {}
    unique_labs_g2 = {}

    duplication_rates_distributions = pd.DataFrame(columns=["thres","group"])
    #pdb.set_trace()
    
    for i,row in unique_vals.iterrows():
        unique_vals.at[i,"n_samples"] = dupe_rates_df[dupe_rates_df['group']==row['group']][dupe_rates_df['thres']==thres]['n_samples'].sum()
        unique_vals.at[i,"n_labs"] = dupe_rates_df[dupe_rates_df['group']==row['group']][dupe_rates_df['thres']==thres].dropna().drop_duplicates('lab_name'\
                                                                                                                            ).shape[0]

        for thres in [0.9,0.95,1]:
            dfx = dupe_rates_df[(dupe_rates_df['group']==row['group']) & (dupe_rates_df['thres']==thres)]
            ### THIS SETS UNIQUE LABS
            if row['group'] == "Same lab same permit": 
                unique_vals.at[i,f"{thres}_unique_labs"] =  dfx[dfx['n_dups']>0].drop_duplicates('lab_name').shape[0]
                unique_vals.at[i,f"{thres}_unique_labs_percent"] =  dfx[dfx['n_dups']>0].drop_duplicates('lab_name').shape[0]\
                                                                    /dfx[['lab_name']].dropna().drop_duplicates('lab_name').shape[0] * 100
                unique_labs_g1[thres]=(dfx[dfx['n_dups']>0])

            if row['group'] == "Same lab diff permit": 
                unique_vals.at[i,f"{thres}_unique_labs"] =  dfx[dfx['n_dups']>0].drop_duplicates('lab_name').shape[0]
                unique_vals.at[i,f"{thres}_unique_labs_percent"] =  dfx[dfx['n_dups']>0].drop_duplicates('lab_name').shape[0]\
                                                                        /dfx[['lab_name']].dropna().drop_duplicates('lab_name').shape[0] * 100

                unique_labs_g2[thres]=(dfx[dfx['n_dups']>0])
            ### THIS SETS UNIQUE PERMITS FOR DUPLICATES
            unique_vals.at[i,f"{thres}_dup_permits"] = dfx[dfx['n_dups']>0].drop_duplicates('npdes_permit_id').shape[0]
            unique_vals.at[i,f"{thres}_total_permits"] = dfx.drop_duplicates('npdes_permit_id').shape[0]
            assert dupe_rates_df[dupe_rates_df['group']==row['group']][dupe_rates_df['thres']==thres]["n_dups"].sum() == dfx["n_dups"].sum()
            unique_vals.at[i,f"{thres}_n_dups"] = dupe_rates_df[dupe_rates_df['group']==row['group']][dupe_rates_df['thres']==thres]["n_dups"].sum()
            unique_vals.at[i,f"{thres}_dup_rate"] = round(dupe_rates_df[dupe_rates_df['group']==row['group']]\
                                                [dupe_rates_df['thres']==thres]["n_dups"].sum()\
                                                      / dupe_rates_df[dupe_rates_df['group']==row['group']][dupe_rates_df['thres']==thres]['n_samples'].sum()*1000,3)
            unique_vals.at[i,"n_samples"] = dupe_rates_df[dupe_rates_df['group']==row['group']][dupe_rates_df['thres']==thres]['n_samples'].sum()

    
    
    unique_vals.transpose().to_csv(os.path.join(OUT, "duplication_rate_analysis.csv"))
    cols = unique_vals.columns.tolist()
    new_cols = cols[0:4]+  [cols[8]]  + [cols[13]] 
    new_cols2 = cols[0:5] + cols[9:11] + cols[14:16]
    unique_vals[new_cols2].transpose().to_latex(os.path.join(OUT, "duplication_rate_analysis.tex"))

    print(unique_vals)

    ### Version that separates out mixed and homogenous submitters:
    
    ### FIND OUT HOW THE Number of Duplications are CHANGING ACROSS GROUP
    unique_vals_split = pd.DataFrame()

    unique_vals_split['group'] = ['Same permit', 'Same lab same permit', 'Same permit no lab (mixed permits)', 'Same permit same lab (mixed permits)', 'Same permit different source']
    unique_vals_split['n_samples'] = 0
    #unique_vals_split["n_labs"] = 0
 
    unique_vals_split["0.9_n_dups"] = 0
    unique_vals_split["0.9_dup_rate"] = 0.0
    unique_vals_split["0.95_dup_permits"] = 0.0
    unique_vals_split["0.9_total_permits"] = 0.0
    #unique_vals_split["0.9_unique_labs"] = np.nan
    #unique_vals_split["0.9_unique_labs_percent"] = np.nan


    unique_vals_split["0.95_n_dups"] = 0
    unique_vals_split["0.95_dup_rate"] = 0.0
    unique_vals_split["0.95_dup_permits"] = 0.0
    unique_vals_split["0.95_total_permits"] = 0.0
    #unique_vals_split["0.95_unique_labs"] = np.nan
    #unique_vals_split["0.95_unique_labs_percent"] = np.nan


    unique_vals_split["1_n_dups"] = 0
    unique_vals_split["1_dup_rate"] = 0.0
    unique_vals_split["1_dup_permits"] = 0.0
    unique_vals_split["1_total_permits"] = 0.0
    #nique_vals_split["1_unique_labs"] = np.nan
    #unique_vals_split["1_unique_labs_percent"] = np.nan

    duplication_rates_distributions = pd.DataFrame(columns=["thres","group"])
    #pdb.set_trace()
    
    #mixed_submission_permits = dupe_rates_df[dupe_rates_df['group']=='Same permit']['npdes_permit_id'].drop_duplicates()
    #mixed_submission_permits = mixed_submission_permits[mixed_submission_permits.isin(dupe_rates_df[dupe_rates_df['group']=='Same lab same permit']['npdes_permit_id'].drop_duplicates())]
    for i,row in unique_vals_split.iterrows():
        # if row['group'] == 'Same permit no lab (mixed permits)':
        #     group_df = dupe_rates_df[dupe_rates_df['group'] == 'Same permit']
        #     group_df = group_df[group_df['npdes_permit_id'].isin(mixed_submission_permits)]
        # elif row['group'] == 'Same permit same lab (mixed permits)':
        #     group_df = dupe_rates_df[dupe_rates_df['group'] == 'Same lab same permit']
        #     group_df = group_df[group_df['npdes_permit_id'].isin(mixed_submission_permits)]
        # elif (row['group'] != 'Same lab diff permit') and (row['group'] != 'Same permit different source'):
        #     group_df = dupe_rates_df[dupe_rates_df['group']==row['group']]
        #     group_df = group_df[~group_df['npdes_permit_id'].isin(mixed_submission_permits)]
        # else:
        group_df = dupe_rates_df[dupe_rates_df['group']==row['group']]
        unique_vals_split.at[i,"n_samples"] = group_df[group_df['thres']==thres]['n_samples'].sum()

        #unique_vals_split.at[i,"n_labs"] = group_df[group_df['thres']==thres].dropna().drop_duplicates('lab_name'\
        #                                                                                                                    ).shape[0]
        
        for thres in [0.9,0.95,1]:
            dfx = group_df[(group_df['thres']==thres)]
            # ### THIS SETS UNIQUE LABS
            # if row['group'] == 'Same lab same permit':
            #     if dfx[['lab_name']].dropna().drop_duplicates('lab_name').shape[0] == 0:
            #         unique_vals_split.at[i,f"{thres}_unique_labs"] = 0
            #         unique_vals_split.at[i,f"{thres}_unique_labs_percent"] = 0
            #     else:
            #         unique_vals_split.at[i,f"{thres}_unique_labs"] =  dfx[dfx['n_dups']>0].drop_duplicates('lab_name').shape[0]
            #         if dfx[['lab_name']].dropna().drop_duplicates('lab_name').shape[0] == 0:
            #             unique_vals_split.at[i,f"{thres}_unique_labs_percent"] = 0
            #         else:
            #             unique_vals_split.at[i,f"{thres}_unique_labs_percent"] =  dfx[dfx['n_dups']>0].drop_duplicates('lab_name').shape[0]\
            #                                                             /dfx[['lab_name']].dropna().drop_duplicates('lab_name').shape[0] * 100


            ### THIS SETS UNIQUE PERMITS FOR DUPLICATES
            unique_vals_split.at[i,f"{thres}_dup_permits"] = dfx[dfx['n_dups']>0].drop_duplicates('npdes_permit_id').shape[0]
            unique_vals_split.at[i,f"{thres}_total_permits"] = dfx.drop_duplicates('npdes_permit_id').shape[0]
            unique_vals_split.at[i,f"{thres}_n_dups"] = dfx["n_dups"].sum()
            unique_vals_split.at[i,f"{thres}_dup_rate"] = round(dfx["n_dups"].sum()\
                                                      / dfx['n_samples'].sum()*1000,3)

    
    
    unique_vals_split.transpose().to_csv(os.path.join(OUT, "duplication_rate_analysis_mixed_separate.csv"))
    cols = unique_vals_split.columns.tolist()
    #new_cols = cols[0:4]+  [cols[8]]  + [cols[13]] 
    #new_cols2 = cols[0:5] + cols[9:11] + cols[14:16]
    unique_vals_split.transpose().to_latex(os.path.join(OUT, "duplication_rate_analysis_mixed_separate.tex"))


    #pdb.set_trace()
    g1_labs = {}
    g2_labs = {}
    big_setg1 = set()
    big_setg2 = set()

    for thres in reversed([0.9,0.95,1]):
        #get name of the list
        placeholder1 = unique_labs_g1[thres].drop_duplicates('lab_name')['lab_name'].tolist()
        for elem in placeholder1[:]:
            if elem in big_setg1:
                placeholder1.remove(elem)
            else:
                big_setg1.add(elem)
        g1_labs[thres] = placeholder1 + [len(placeholder1)]    

        placeholder = unique_labs_g2[thres].drop_duplicates('lab_name')['lab_name'].tolist()
        for elem in placeholder[:]:
            if elem in big_setg2:
                placeholder.remove(elem)
            else:
                big_setg2.add(elem)
        g2_labs[thres] = placeholder + [len(big_setg2)] + [f"Shared labs: {len(big_setg2.intersection(big_setg1))}"]
        print(len(g1_labs[thres])," vs ",len(g2_labs[thres]),f"for thres {thres}", f"intersection size {len(big_setg2.intersection(big_setg1))}")
    
    g1_labs = pd.DataFrame(dict([ (k,pd.Series(v)) for k,v in g1_labs.items() ]))
    g2_labs = pd.DataFrame(dict([ (k,pd.Series(v)) for k,v in g2_labs.items() ]))
    g1_labs.to_csv(os.path.join(OUT, "group2_labs.csv"))
    g2_labs.to_csv(os.path.join(OUT, "group3_labs.csv")) 
    labs_only = dupe_rates_df[["lab_name","npdes_permit_id"]]

    
    print('Done')
    print("Time Elapsed: ", datetime.now()-start)

    engine.dispose()
    if not lcr_tunnel is None:
        lcr_tunnel.close()
