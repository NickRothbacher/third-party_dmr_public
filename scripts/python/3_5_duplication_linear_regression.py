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
from argparse import ArgumentParser

import statsmodels.api as sm
import statsmodels.formula.api as smf
from stargazer.stargazer import Stargazer
#import sshtunnel
sys.path.insert(0, "../scripts")
from utils import *

sns.set_theme()
sns.set_context("talk")
sns.set_style("whitegrid", {'axes.grid' : False})

def n_dups_cal(x):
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
def get_dupe_rate(df, entity, group):
    dup_rate = df[df['group'] == group].groupby(entity)['similarity'].agg([('n_samples',"count"),('n_dups',n_dups_cal)]).reset_index()   
    dup_rate['dup_rate'] = (
        1000*dup_rate['n_dups'] / dup_rate['n_samples']).replace(np.inf, 0)
    dup_rate['group'] = group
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
    G3_COMBS = 'group3_'+configs['group_combs_name']

    global combs_dict
    combs_dict = {'group1':G1_COMBS,'group2':G2_COMBS,'group3':G3_COMBS,}

    # these results tables must exist on the Postgres server
    G1_RESULTS = 'group1_'+configs['group_results_name']
    G2_RESULTS = 'group2_'+configs['group_results_name']
    G3_RESULTS = 'group3_'+configs['group_results_name']

    global results_dict 
    results_dict = {'group1':G1_RESULTS,'group2':G2_RESULTS,'group3':G3_RESULTS,}

    # these results tables must exist on the Postgres server
    G1_mped_diff = 'group1_'+configs['group_mped_diff']
    G2_mped_diff = 'group2_'+configs['group_mped_diff']
    G3_mped_diff = 'group3_'+configs['group_mped_diff']
    global mped_diff_dict 
    mped_diff_dict = {'group1':G1_mped_diff,'group2':G2_mped_diff,'group3':G3_mped_diff,}
    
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
    uncertain_permits = pd.read_csv(uncertain_permits_file)
    print(results_dict)
    print(combs_dict)
    print(DMR_MATRIX_NAME)

    print("Loading data")
    GROUPS = combs_dict.keys()
  
    ## state lab certification policies
    lab_cert_reqs = pd.read_csv(Path(config['shared_data_directory']) / 'lab_certification_requirements_clean.csv', low_memory=False)
    #we code "Uncertain" NPDES certification labels as "Yes" to be safe
    lab_cert_reqs['certification_requirement'] = ['No certification required' if x == 'No' else 'Certification required' for x in lab_cert_reqs['NPDES cert (nic label)']]
    lab_cert_reqs['certification_required'] = [0 if x == 'No' else 1 for x in lab_cert_reqs['NPDES cert (nic label)']]
    state_abbrev = pd.read_csv(Path(config['shared_data_directory']) / 'state_abbreviations.csv')
    lab_cert_reqs = lab_cert_reqs.merge(state_abbrev, left_on = 'Jurisdiction', right_on = 'State')
    lab_cert_reqs['State'] = lab_cert_reqs['Postal Abbr.']

    #make a postgres+pyscopg2 engine
    engine, lcr_tunnel = db_connect(config)
 
    pair_dfs = []
    dupe_rates_df = []
    
    #DO FIRST GROUP
    if consecutive_periods:
        sql = """
        WITH sic AS ( 
        select distinct on (npdes_permit_id) npdes_permit_id, 
        primary_indicator_flag, sic_code
        from npdes_sic_codes
        order BY npdes_permit_id, primary_indicator_flag desc
        ),
        g2_permits AS (
        select distinct npdes_permit_id 
        from {4})
        SELECT g1.npdes_permit_id, g1.similarity, g1.permit_state,
                    g1.n_shared_params, g1.max_n_value_params, g1.prop_params_shared,
                    p.facility_type_indicator, p.wastewater_permit_flag,
                    p.stormwater_permit_flag, p.sewage_permit_flag,
                    p.individual_permit_flag, p.general_permit_flag,
                    p.major_permit_flag, sic.sic_code, sic.primary_indicator_flag
        FROM {0} g1
        left join {1} diff on g1.combid = diff.combid
        left join icis_permits p on g1.npdes_permit_id =p.npdes_permit_id 
        left join sic on g1.npdes_permit_id = sic.npdes_permit_id 
        left join g2_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
        WHERE (diff.same_period = 1 or diff.one_period = 1)
        and g1.n_shared_params >= {2} 
        and g1.prop_params_shared >= {3} 
        and p.version_nmbr=0
        and g2.npdes_permit_id is null;
        """.format(results_dict['group1'], mped_diff_dict['group1'], n_shared_params, prop_shared_params, results_dict['group2'])
    else:  
        sql = """
        WITH sic AS ( 
        select distinct on (npdes_permit_id) npdes_permit_id, 
        primary_indicator_flag, sic_code
        from npdes_sic_codes
        order BY npdes_permit_id, primary_indicator_flag desc
        ),
        g2_permits AS (
        select distinct npdes_permit_id 
        from {4})
        SELECT g1.npdes_permit_id, g1.similarity, g1.permit_state,
                    g1.n_shared_params, g1.max_n_value_params, g1.prop_params_shared,
                    p.facility_type_indicator, p.wastewater_permit_flag,
                    p.stormwater_permit_flag, p.sewage_permit_flag,
                    p.individual_permit_flag, p.general_permit_flag,
                    p.major_permit_flag, sic.sic_code, sic.primary_indicator_flag
        FROM {0} g1
        left join icis_permits p on g1.npdes_permit_id =p.npdes_permit_id 
        left join sic on g1.npdes_permit_id = sic.npdes_permit_id 
        left join g2_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
        WHERE g1.n_shared_params >= {1} 
        and g1.prop_params_shared >= {2} 
        and p.version_nmbr=0
        and g2.npdes_permit_id is null""".format(results_dict['group1'], n_shared_params, prop_shared_params, results_dict['group2'])
    df = pd.read_sql(sql, con=engine)
    df = df[(~df['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))]

    df['sic_category'] = get_sic_category(df['sic_code'])
    df['dupe_flag'] = (df['similarity'] >= thres).astype(int)
    df['state'] = df['permit_state']
    df['group'] = 'Same permit'
    df['uses_lab'] = 0
    df['potw'] = (df['facility_type_indicator'] == 'POTW').astype(int)

    permit_info = df.groupby('npdes_permit_id').first().reset_index()
    pair_dfs.append(df[['npdes_permit_id', 'similarity','dupe_flag', 'group', 'uses_lab',
                        'state', 'n_shared_params', 'max_n_value_params',
                            'potw', 'wastewater_permit_flag',
                            'stormwater_permit_flag', 'sewage_permit_flag', 
                            'individual_permit_flag', 'general_permit_flag',
                            'major_permit_flag', 'sic_category']])
    dup_rate = get_dupe_rate(df, 'npdes_permit_id', 'Same permit')
    dup_rate = dup_rate.merge(permit_info, on='npdes_permit_id', how='left')
    dupe_rates_df.append(dup_rate)
    
    #DO SECOND GROUP
    if consecutive_periods:
        sql = """
        WITH sic AS ( 
            select distinct on (npdes_permit_id) npdes_permit_id, 
            primary_indicator_flag, sic_code
            from npdes_sic_codes
            order BY npdes_permit_id, primary_indicator_flag desc
        ),
        g1_permits AS (
        select distinct npdes_permit_id 
        from {4})
        SELECT g2.npdes_permit_id, g2.lab_name, g2.similarity, g2.permit_state,
                        g2.n_shared_params, g2.max_n_value_params, g2.prop_params_shared,
                        p.facility_type_indicator, p.wastewater_permit_flag,
                        p.stormwater_permit_flag, p.sewage_permit_flag,
                        p.individual_permit_flag, p.general_permit_flag,
                        p.major_permit_flag, sic.sic_code, sic.primary_indicator_flag 
        FROM {0} g2
        left join {1} diff on g2.combid = diff.combid
        left join icis_permits p on g2.npdes_permit_id =p.npdes_permit_id 
        left join sic on g2.npdes_permit_id = sic.npdes_permit_id 
        left join g1_permits g1 on g2.npdes_permit_id = g1.npdes_permit_id
        WHERE (diff.same_period = 1 or diff.one_period = 1)
        and g2.n_shared_params >= {2} 
        and g2.prop_params_shared >= {3} 
        and p.version_nmbr=0
        and g1.npdes_permit_id is null;""".format(results_dict['group2'], mped_diff_dict['group2'], n_shared_params, prop_shared_params, results_dict['group1'])
    else:
        sql = """
        WITH sic AS ( 
            select distinct on (npdes_permit_id) npdes_permit_id, 
            primary_indicator_flag, sic_code
            from npdes_sic_codes
            order BY npdes_permit_id, primary_indicator_flag desc
        ),
        g1_permits AS (
        select distinct npdes_permit_id 
        from {4})
        SELECT g2.npdes_permit_id, g2.lab_name, g2.similarity, g2.permit_state,
                        g2.n_shared_params, g2.max_n_value_params, g2.prop_params_shared,
                        p.facility_type_indicator, p.wastewater_permit_flag,
                        p.stormwater_permit_flag, p.sewage_permit_flag,
                        p.individual_permit_flag, p.general_permit_flag,
                        p.major_permit_flag, sic.sic_code, sic.primary_indicator_flag 
        FROM {0} g2
        left join icis_permits p on g2.npdes_permit_id =p.npdes_permit_id 
        left join sic on g2.npdes_permit_id = sic.npdes_permit_id 
        left join g1_permits g1 on g2.npdes_permit_id = g1.npdes_permit_id
        WHERE g2.n_shared_params >= {1} 
        and g2.prop_params_shared >= {2} 
        and p.version_nmbr=0
        and g1.npdes_permit_id is null""".format(results_dict['group2'], n_shared_params, prop_shared_params)
    df = pd.read_sql(sql, con=engine)
    print(sql)
    print(df.shape)
    df = df[(~df['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))]

    df['sic_category'] = get_sic_category(df['sic_code'])
    df['dupe_flag'] = (df['similarity'] >= thres).astype(int)

    df['group'] = 'Same lab same permit'
    df['uses_lab'] = 1
    df['state'] = df['permit_state']
    df['potw'] = (df['facility_type_indicator'] == 'POTW').astype(int)
    pair_dfs.append(df[['npdes_permit_id', 'similarity','dupe_flag','group','uses_lab', 'state',
                            'n_shared_params', 'max_n_value_params',
                            'potw', 'wastewater_permit_flag',
                            'stormwater_permit_flag', 'sewage_permit_flag', 
                            'individual_permit_flag', 'general_permit_flag',
                            'major_permit_flag', 'sic_category']])
    permit_info = df.groupby('npdes_permit_id').first().reset_index()
    dup_rate = get_dupe_rate(df, ['lab_name', 'npdes_permit_id'], 'Same lab same permit')
    dup_rate = dup_rate.merge(permit_info, on='npdes_permit_id', how='left')
    dupe_rates_df.append(dup_rate)

    result_df = pd.concat(pair_dfs, ignore_index=True)
    dupe_rates_df = pd.concat(dupe_rates_df,ignore_index=True)
    dupe_rates_df = dupe_rates_df.merge(lab_cert_reqs, left_on='state', right_on='State')

    result_df['wastewater_permit_flag'] = result_df['wastewater_permit_flag'].astype('int')
    result_df['sewage_permit_flag'] = result_df['sewage_permit_flag'].astype('int')
    result_df['stormwater_permit_flag'] = result_df['stormwater_permit_flag'].astype('int')
    result_df['individual_permit_flag'] = result_df['individual_permit_flag'].astype('int')
    result_df['general_permit_flag'] = result_df['general_permit_flag'].astype('int')
    result_df['major_permit_flag'] = result_df['major_permit_flag'].astype('int')

    #mixed_submission_permits = result_df[result_df['uses_lab']==0]['npdes_permit_id'].drop_duplicates()
    #mixed_submission_permits = mixed_submission_permits[mixed_submission_permits.isin(result_df[result_df['uses_lab']==1]['npdes_permit_id'].drop_duplicates())]
    
    #dupe_rates_df = dupe_rates_df[~dupe_rates_df['npdes_permit_id'].isin(mixed_submission_permits)]
    #result_df = result_df[~result_df['npdes_permit_id'].isin(mixed_submission_permits)]
    print(result_df.shape[0], result_df['npdes_permit_id'].drop_duplicates().shape[0])
    result_df = result_df.merge(lab_cert_reqs, left_on= 'state', right_on = 'State')
    result_df.groupby(['group', 'certification_requirement'])['similarity']\
        .agg([('n_samples',"count"),('n_dups',n_dups_cal)])\
        .assign(dupe_rate = lambda x: (1000 * x.n_dups/x.n_samples).replace(np.inf, 0))\
        .unstack().to_latex(os.path.join(OUT,'dupe_rate_cert_req_crosstab.tex'),index=True)
 #next duplication binary OLS (Linear Prob Model) with state FE
    interaction_model = smf.ols('dupe_flag ~ uses_lab + certification_required + uses_lab*certification_required', data = result_df)
    print(interaction_model.fit().summary())
    interaction_model_fit = interaction_model.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    print(interaction_model_fit.summary())
    with open(os.path.join(OUT, 'lpm_certification_interaction_no_mixed.txt'), 'w') as f:
        f.write(interaction_model_fit.summary().as_text())
    sg = Stargazer([interaction_model_fit])
    sg.rename_covariates({
                        'uses_lab': 'using lab',
                        'certification_required': 'lab certification requirement',
                        'uses_lab:certification_required': 'using lab X lab certification requirement'})
    sg.covariate_order(['uses_lab', 'certification_required',
                        'uses_lab:certification_required', 'Intercept'
                        ])
    sg.significant_digits(6)
    with open(os.path.join(OUT, 'lpm_certification_interaction_no_mixed.tex'), 'w') as f:
        f.write(sg.render_latex())
    print(result_df[['dupe_flag', 'certification_required', 'uses_lab']].corr())

    dupes_model1 = smf.ols('dupe_flag ~ uses_lab ',
                          data = result_df)
    dupes_fit1 = dupes_model1.fit()
    dupes_model1a = smf.ols('dupe_flag ~ uses_lab + certification_required ',
                        data = result_df)
    dupes_fit1a = dupes_model1a.fit()
    dupes_model2 = smf.ols('dupe_flag ~ uses_lab + state',
                          data = result_df)
    dupes_fit2 = dupes_model2.fit()
    dupes_model3 = smf.ols('dupe_flag ~ uses_lab + state + sic_category',
                          data = result_df)
    dupes_fit3 = dupes_model3.fit()
    dupes_model4 = smf.ols('dupe_flag ~ uses_lab + potw + state + sic_category',
                          data = result_df)
    dupes_fit4 = dupes_model4.fit()
    dupes_model5 = smf.ols('dupe_flag ~ uses_lab + wastewater_permit_flag + stormwater_permit_flag + sewage_permit_flag + state + sic_category',
                          data = result_df)
    dupes_fit5 = dupes_model5.fit()
    dupes_model6 = smf.ols('dupe_flag ~ uses_lab + general_permit_flag + major_permit_flag + sic_category + state + sic_category',
                    data = result_df)
    dupes_fit6 = dupes_model6.fit()
    dupes_model7 = smf.ols('dupe_flag ~ uses_lab + certification_required +  potw + wastewater_permit_flag + stormwater_permit_flag + sewage_permit_flag  + general_permit_flag + major_permit_flag + sic_category',
                                  result_df)
    dupes_model_fit7 = dupes_model7.fit()
    dupes_model = smf.ols('dupe_flag ~ uses_lab + certification_required +  potw + wastewater_permit_flag + stormwater_permit_flag + sewage_permit_flag  + general_permit_flag + major_permit_flag + sic_category + state',
                                  result_df)
    dupes_model_fit = dupes_model.fit()


    print(dupes_model_fit.summary())
    with open(os.path.join(OUT, 'binary_dupe_ols_summary_state_fe_no_mixed.txt'), 'w') as f:
        f.write(dupes_model_fit.summary().as_text())

    sg = Stargazer([dupes_fit1, dupes_fit1a, dupes_fit2, dupes_fit3, dupes_fit4, dupes_fit5, dupes_fit6, dupes_model_fit7, dupes_model_fit])
    sg.rename_covariates({
                        'uses_lab': 'using lab',
                        'certification_required': 'lab certification requirement',
                        'potw': 'potw/non-potw',
                        'wastewater_permit_flag': 'wastewater permit',
                        'stormwater_permit_flag': 'stormwater permit',
                        'sewage_permit_flag': 'sewage permit',
                        'general_permit_flag': 'general permit',
                        'major_permit_flag': 'major/minor permit'})
    sg.covariate_order(['uses_lab', 'certification_required', 'potw', 'wastewater_permit_flag', 
                        'stormwater_permit_flag','sewage_permit_flag',
                        'general_permit_flag', 'major_permit_flag', 'Intercept'
                        ])
    sg.significant_digits(6)
    sg.add_line('State Fixed Effects', ["No", "No", "Yes" , "Yes","Yes", "Yes", "Yes", "No", "Yes"])
    sg.add_line('Industry Fixed Effects', ["No", "No", "No", "Yes", "Yes", "Yes", "Yes", "Yes", "Yes"])
    with open(os.path.join(OUT, 'LPM_model_comparison_state_fe_no_mixed.tex'), 'w') as f:
        f.write(sg.render_latex())

 #cluster stderr at permit level:
    dupes_fit_clustered1 = dupes_model1.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    dupes_fit_clustered1a = dupes_model1a.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})

    dupes_fit_clustered2 = dupes_model2.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    dupes_fit_clustered3 = dupes_model3.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    dupes_fit_clustered4 = dupes_model4.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    dupes_fit_clustered5 = dupes_model5.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    dupes_fit_clustered6 = dupes_model6.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    dupes_fit_clustered = dupes_model.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    dupes_fit_clustered7 = dupes_model7.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})

    sg = Stargazer([dupes_fit_clustered1,dupes_fit_clustered1a, dupes_fit_clustered2, dupes_fit_clustered3, 
                     dupes_fit_clustered4,dupes_fit_clustered5, dupes_fit_clustered6, dupes_fit_clustered7, dupes_fit_clustered])
    sg.rename_covariates({
                        'uses_lab': 'Using Third-Party',
                        'certification_required': 'lab certification requirement',
                        'potw': 'POTW',
                        'wastewater_permit_flag': 'Wastewater Permit',
                        'stormwater_permit_flag': 'Stormwater Permit',
                        'sewage_permit_flag': 'Sewage Permit',
                        'general_permit_flag': 'General Permit',
                        'major_permit_flag': 'Major Permit'})
    sg.covariate_order(['uses_lab', 'certification_required', 'potw', 'wastewater_permit_flag', 'stormwater_permit_flag','sewage_permit_flag',
                        'general_permit_flag', 'major_permit_flag', 'Intercept'
                        ])
    sg.significant_digits(6)
    sg.add_line('State Fixed Effects', ["No,", "No", "Yes","Yes", "Yes", "Yes", "Yes", "No", "Yes"])
    sg.add_line('Industry Fixed Effects', ["No", "No","No", "Yes", "Yes", "Yes", "Yes", "Yes", "Yes"])
    with open(os.path.join(OUT, 'LPM_state_fe_clustered_model_comparison_no_mixed.tex'), 'w') as f:
        f.write(sg.render_latex())

# same thing but with uses lab - state fe interaction terms, not in the paper right now but maybe exploratory for our new 
#  lab certification effects model:
    dupes_model_state_interactions = smf.ols('dupe_flag ~ uses_lab * state',
                          data = result_df)
    dupes_fit_interactions = dupes_model_state_interactions.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    print(dupes_fit_interactions.summary())
    with open(os.path.join(OUT, 'binary_dupe_ols_summary_state_lab_interactions_clustered_no_mixed.txt'), 'w') as f:
        f.write(dupes_fit_interactions.summary().as_text())

    
    #we will do 2 linear regressions, group 1 vs 2 by-permit (duplicate rate regression) and group 1 vs 2 by-dmr (binary duplicate regression)
    # this will test the correlation of the duplication rate/presence vs the group
    
    #these models aren't used in the current draft:
    #first the duplication rates OLS:
    # rates_model1 = smf.ols('dup_rate ~ uses_lab',
    #                       data = dupe_rates_df)
    # rates_fit1 = rates_model1.fit()
    # rates_model2 = smf.ols('dup_rate ~ uses_lab + potw',
    #                       data = dupe_rates_df)
    # rates_fit2 = rates_model2.fit()
    # rates_model3 = smf.ols('dup_rate ~ uses_lab +  wastewater_permit_flag + stormwater_permit_flag + sewage_permit_flag ',
    #                       data = dupe_rates_df)
    # rates_fit3 = rates_model3.fit()
    # rates_model4 = smf.ols('dup_rate ~ uses_lab + individual_permit_flag',
    #                       data = dupe_rates_df)
    # rates_fit4 = rates_model4.fit()
    # rates_model5 = smf.ols('dup_rate ~ uses_lab + major_permit_flag ',
    #                     data = dupe_rates_df)
    # rates_fit5 = rates_model5.fit()
    # rates_model6 = smf.ols('dup_rate ~ uses_lab + sic_category',
    #                 data = dupe_rates_df)
    # rates_fit6 = rates_model6.fit()
    # rates_model = smf.ols('dup_rate ~ uses_lab + potw + wastewater_permit_flag + stormwater_permit_flag + sewage_permit_flag + individual_permit_flag + major_permit_flag + sic_category',
    #                       data = dupe_rates_df)
    # rates_fit = rates_model.fit()
    # print(rates_fit.summary())
    # with open(os.path.join(OUT, 'rates_ols_summary.txt'), 'w') as f:
    #     f.write(rates_fit.summary().as_text())

    # sg = Stargazer([rates_fit1, rates_fit2, rates_fit3, rates_fit4, rates_fit5, rates_fit6, rates_fit])
    # sg.rename_covariates({
    #                     'uses_lab': 'using lab',
    #                     'potw': 'potw/non-potw',
    #                     'wastewater_permit_flag': 'wastewater permit',
    #                     'stormwater_permit_flag': 'stormwater permit',
    #                     'sewage_permit_flag': 'sewage permit',
    #                     'individual_permit_flag': 'individual/non-individual permit',
    #                     'major_permit_flag': 'major/minor permit',
    #                     'sic_category[T.Construction]': 'sic category: Construction',
    #                     'sic_category[T.Manufacturing]': 'sic category: Manufacturing',
    #                     'sic_category[T.Mining]': 'sic category: Mining',
    #                     'sic_category[T.NA]': 'sic code missing',
    #                     'sic_category[T.Nonclassifiable]': 'sic category: Nonclassifiable',
    #                     'sic_category[T.Public Administration]': 'sic category: Public Administration',
    #                     'sic_category[T.Services]': 'sic category: Services',
    #                     'sic_category[T.Trade, Retail, Finance, Insurance, and Real Estate]': 'sic category: Trade, Retail, Finance, Insurance, and Real Estate',
    #                     'sic_category[T.Transportation and Communications]': 'sic category: Transportation and Communications',
    #                     'sic_category[T.Utilities (Other)]': 'sic category: Utilities (Other)',
    #                     'sic_category[T.Utilities (Wastewater, Sewage, and Water Supply)]': 'sic category: Utilities (Wastewater, Sewage, and Water Supply)'
    #                     })
    # sg.covariate_order(['uses_lab', 'potw', 'wastewater_permit_flag', 'stormwater_permit_flag','sewage_permit_flag',
    #                     'individual_permit_flag', 'major_permit_flag', 
    #                     'sic_category[T.Mining]', 'sic_category[T.Construction]', 'sic_category[T.Manufacturing]', 
    #                     'sic_category[T.Transportation and Communications]', 'sic_category[T.Utilities (Other)]', 
    #                     'sic_category[T.Utilities (Wastewater, Sewage, and Water Supply)]',
    #                     'sic_category[T.Services]', 'sic_category[T.Trade, Retail, Finance, Insurance, and Real Estate]',
    #                     'sic_category[T.Public Administration]', 'sic_category[T.Nonclassifiable]', 
    #                     'sic_category[T.NA]', 'Intercept'
    #                     ])
    # with open(os.path.join(OUT, 'rates_ols_model_comparison.tex'), 'w') as f:
    #     f.write(sg.render_latex())
        
    # #also permit binary regression:
    # dupe_rates_df['has_dupe'] = (dupe_rates_df['dup_rate'] > 0).astype(int)
    # permit_model1 = smf.ols('has_dupe ~ uses_lab',
    #                       data = dupe_rates_df)
    # permit_fit1 = permit_model1.fit()
    # permit_model2 = smf.ols('has_dupe ~ uses_lab + potw',
    #                       data = dupe_rates_df)
    # permit_fit2 = permit_model2.fit()
    # permit_model3 = smf.ols('has_dupe ~ uses_lab +  wastewater_permit_flag + stormwater_permit_flag + sewage_permit_flag ',
    #                       data = dupe_rates_df)
    # permit_fit3 = permit_model3.fit()
    # permit_model4 = smf.ols('has_dupe ~ uses_lab + individual_permit_flag',
    #                       data = dupe_rates_df)
    # permit_fit4 = permit_model4.fit()
    # permit_model5 = smf.ols('has_dupe ~ uses_lab + major_permit_flag ',
    #                     data = dupe_rates_df)
    # permit_fit5 = permit_model5.fit()
    # permit_model6 = smf.ols('has_dupe ~ uses_lab + sic_category',
    #                 data = dupe_rates_df)
    # permit_fit6 = permit_model6.fit()
    # permit_model = smf.ols('has_dupe ~ uses_lab + potw + wastewater_permit_flag + stormwater_permit_flag + sewage_permit_flag + individual_permit_flag + major_permit_flag + sic_category',
    #                       data = dupe_rates_df)
    # permit_fit = permit_model.fit()
    # print(permit_fit.summary())
    # with open(os.path.join(OUT, 'permit_lpm_summary.txt'), 'w') as f:
    #     f.write(permit_fit.summary().as_text())

    # sg = Stargazer([permit_fit1, permit_fit2, permit_fit3, permit_fit4, permit_fit5, permit_fit6, permit_fit])
    # sg.rename_covariates({
    #                     'uses_lab': 'using lab',
    #                     'potw': 'potw/non-potw',
    #                     'wastewater_permit_flag': 'wastewater permit',
    #                     'stormwater_permit_flag': 'stormwater permit',
    #                     'sewage_permit_flag': 'sewage permit',
    #                     'individual_permit_flag': 'individual/non-individual permit',
    #                     'major_permit_flag': 'major/minor permit',
    #                     'sic_category[T.Construction]': 'sic category: Construction',
    #                     'sic_category[T.Manufacturing]': 'sic category: Manufacturing',
    #                     'sic_category[T.Mining]': 'sic category: Mining',
    #                     'sic_category[T.NA]': 'sic code missing',
    #                     'sic_category[T.Nonclassifiable]': 'sic category: Nonclassifiable',
    #                     'sic_category[T.Public Administration]': 'sic category: Public Administration',
    #                     'sic_category[T.Services]': 'sic category: Services',
    #                     'sic_category[T.Trade, Retail, Finance, Insurance, and Real Estate]': 'sic category: Trade, Retail, Finance, Insurance, and Real Estate',
    #                     'sic_category[T.Transportation and Communications]': 'sic category: Transportation and Communications',
    #                     'sic_category[T.Utilities (Other)]': 'sic category: Utilities (Other)',
    #                     'sic_category[T.Utilities (Wastewater, Sewage, and Water Supply)]': 'sic category: Utilities (Wastewater, Sewage, and Water Supply)'
    #                     })
    # sg.covariate_order(['uses_lab', 'potw', 'wastewater_permit_flag', 'stormwater_permit_flag','sewage_permit_flag',
    #                     'individual_permit_flag', 'major_permit_flag', 
    #                     'sic_category[T.Mining]', 'sic_category[T.Construction]', 'sic_category[T.Manufacturing]', 
    #                     'sic_category[T.Transportation and Communications]', 'sic_category[T.Utilities (Other)]', 
    #                     'sic_category[T.Utilities (Wastewater, Sewage, and Water Supply)]',
    #                     'sic_category[T.Services]', 'sic_category[T.Trade, Retail, Finance, Insurance, and Real Estate]',
    #                     'sic_category[T.Public Administration]', 'sic_category[T.Nonclassifiable]', 
    #                     'sic_category[T.NA]', 'Intercept'
    #                     ])
    # with open(os.path.join(OUT, 'permit_lpm_model_comparison.tex'), 'w') as f:
    #     f.write(sg.render_latex())

    # #next duplication binary OLS (Linear Prob Model)
    # dupes_model1 = smf.ols('dupe_flag ~ uses_lab',
    #                       data = result_df)
    # dupes_fit1 = dupes_model1.fit()
    # dupes_model2 = smf.ols('dupe_flag ~ uses_lab + potw',
    #                       data = result_df)
    # dupes_fit2 = dupes_model2.fit()
    # dupes_model3 = smf.ols('dupe_flag ~ uses_lab +  wastewater_permit_flag + stormwater_permit_flag + sewage_permit_flag ',
    #                       data = result_df)
    # dupes_fit3 = dupes_model3.fit()
    # dupes_model4 = smf.ols('dupe_flag ~ uses_lab + individual_permit_flag + general_permit_flag ',
    #                       data = result_df)
    # dupes_fit4 = dupes_model4.fit()
    # dupes_model5 = smf.ols('dupe_flag ~ uses_lab + major_permit_flag ',
    #                     data = result_df)
    # dupes_fit5 = dupes_model5.fit()
    # dupes_model6 = smf.ols('dupe_flag ~ uses_lab + sic_category',
    #                 data = result_df)
    # dupes_fit6 = dupes_model6.fit()
    # dupes_model = smf.ols('dupe_flag ~ uses_lab + potw + wastewater_permit_flag + stormwater_permit_flag + sewage_permit_flag + individual_permit_flag + general_permit_flag + major_permit_flag + sic_category',
    #                               result_df)
    # dupes_model_fit = dupes_model.fit()
    # print(dupes_model_fit.summary())
    # with open(os.path.join(OUT, 'binary_dupe_ols_summary.txt'), 'w') as f:
    #     f.write(dupes_model_fit.summary().as_text())

    # sg = Stargazer([dupes_fit1, dupes_fit2, dupes_fit3, dupes_fit4, dupes_fit5, dupes_fit6, dupes_model_fit])
    # sg.rename_covariates({
    #                     'uses_lab': 'using lab',
    #                     'potw': 'potw/non-potw',
    #                     'wastewater_permit_flag': 'wastewater permit',
    #                     'stormwater_permit_flag': 'stormwater permit',
    #                     'sewage_permit_flag': 'sewage permit',
    #                     'individual_permit_flag': 'individual/non-individual permit',
    #                     'major_permit_flag': 'major/minor permit',
    #                     'sic_category[T.Construction]': 'sic category: Construction',
    #                     'sic_category[T.Manufacturing]': 'sic category: Manufacturing',
    #                     'sic_category[T.Mining]': 'sic category: Mining',
    #                     'sic_category[T.NA]': 'sic code missing',
    #                     'sic_category[T.Nonclassifiable]': 'sic category: Nonclassifiable',
    #                     'sic_category[T.Public Administration]': 'sic category: Public Administration',
    #                     'sic_category[T.Services]': 'sic category: Services',
    #                     'sic_category[T.Trade, Retail, Finance, Insurance, and Real Estate]': 'sic category: Trade, Retail, Finance, Insurance, and Real Estate',
    #                     'sic_category[T.Transportation and Communications]': 'sic category: Transportation and Communications',
    #                     'sic_category[T.Utilities (Other)]': 'sic category: Utilities (Other)',
    #                     'sic_category[T.Utilities (Wastewater, Sewage, and Water Supply)]': 'sic category: Utilities (Wastewater, Sewage, and Water Supply)'
    #                     })
    # sg.covariate_order(['uses_lab', 'potw', 'wastewater_permit_flag', 'stormwater_permit_flag','sewage_permit_flag',
    #                     'individual_permit_flag', 'major_permit_flag', 
    #                     'sic_category[T.Mining]', 'sic_category[T.Construction]', 'sic_category[T.Manufacturing]', 
    #                     'sic_category[T.Transportation and Communications]', 'sic_category[T.Utilities (Other)]', 
    #                     'sic_category[T.Utilities (Wastewater, Sewage, and Water Supply)]',
    #                     'sic_category[T.Services]', 'sic_category[T.Trade, Retail, Finance, Insurance, and Real Estate]',
    #                     'sic_category[T.Public Administration]', 'sic_category[T.Nonclassifiable]', 
    #                     'sic_category[T.NA]', 'Intercept'
    #                     ])
    # sg.significant_digits(6)
    # with open(os.path.join(OUT, 'LPM_model_comparison.tex'), 'w') as f:
    #     f.write(sg.render_latex())

    # #cluster stderr at permit level:
    # dupes_fit_clustered1 = dupes_model1.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    # dupes_fit_clustered2 = dupes_model2.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    # dupes_fit_clustered3 = dupes_model3.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    # dupes_fit_clustered4 = dupes_model4.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    # dupes_fit_clustered5 = dupes_model5.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    # dupes_fit_clustered6 = dupes_model6.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})
    # dupes_fit_clustered = dupes_model.fit(cov_type='cluster', cov_kwds={'groups':result_df['npdes_permit_id']})

    # sg = Stargazer([dupes_fit_clustered1, dupes_fit_clustered2, dupes_fit_clustered3, dupes_fit_clustered4,
    #                 dupes_fit_clustered5, dupes_fit_clustered6, dupes_fit_clustered])
    # sg.rename_covariates({
    #                     'uses_lab': 'using lab',
    #                     'potw': 'potw/non-potw',
    #                     'wastewater_permit_flag': 'wastewater permit',
    #                     'stormwater_permit_flag': 'stormwater permit',
    #                     'sewage_permit_flag': 'sewage permit',
    #                     'individual_permit_flag': 'individual/non-individual permit',
    #                     'major_permit_flag': 'major/minor permit',
    #                     'sic_category[T.Construction]': 'sic category: Construction',
    #                     'sic_category[T.Manufacturing]': 'sic category: Manufacturing',
    #                     'sic_category[T.Mining]': 'sic category: Mining',
    #                     'sic_category[T.NA]': 'sic code missing',
    #                     'sic_category[T.Nonclassifiable]': 'sic category: Nonclassifiable',
    #                     'sic_category[T.Public Administration]': 'sic category: Public Administration',
    #                     'sic_category[T.Services]': 'sic category: Services',
    #                     'sic_category[T.Trade, Retail, Finance, Insurance, and Real Estate]': 'sic category: Trade, Retail, Finance, Insurance, and Real Estate',
    #                     'sic_category[T.Transportation and Communications]': 'sic category: Transportation and Communications',
    #                     'sic_category[T.Utilities (Other)]': 'sic category: Utilities (Other)',
    #                     'sic_category[T.Utilities (Wastewater, Sewage, and Water Supply)]': 'sic category: Utilities (Wastewater, Sewage, and Water Supply)'
    #                     })
    # sg.covariate_order(['uses_lab', 'potw', 'wastewater_permit_flag', 'stormwater_permit_flag','sewage_permit_flag',
    #                     'individual_permit_flag', 'major_permit_flag', 
    #                     'sic_category[T.Mining]', 'sic_category[T.Construction]', 'sic_category[T.Manufacturing]', 
    #                     'sic_category[T.Transportation and Communications]', 'sic_category[T.Utilities (Other)]', 
    #                     'sic_category[T.Utilities (Wastewater, Sewage, and Water Supply)]',
    #                     'sic_category[T.Services]', 'sic_category[T.Trade, Retail, Finance, Insurance, and Real Estate]',
    #                     'sic_category[T.Public Administration]', 'sic_category[T.Nonclassifiable]', 
    #                     'sic_category[T.NA]', 'Intercept'
    #                     ])
    # sg.significant_digits(6)
    # with open(os.path.join(OUT, 'LPM_clustered_model_comparison.tex'), 'w') as f:
    #     f.write(sg.render_latex())

    engine.dispose()
    if not lcr_tunnel is None:
        lcr_tunnel.close()
