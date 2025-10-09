import matplotlib
matplotlib.use('agg')
import matplotlib.pyplot as plt
import seaborn as sns
import os
import numpy as np
import pandas as pd
import datetime as dt
#!pip3 install python-docx 
import statsmodels.stats.weightstats as ws
import statsmodels.stats.proportion as prop
import scipy
import yaml
import docx
from pathlib import Path
from IPython.display import clear_output
from utils import *
from argparse import ArgumentParser
from tqdm import tqdm

# Set up matplotlib and seaborn styling
plt.style.use('default')
sns.set_theme()
sns.set_context("talk")
sns.set_style("whitegrid", {'axes.grid' : False})


def main(configs):

    engine, tunnel = db_connect(configs)

    STATES = list(set(configs['states']))
    
    PROJECT_DIR = os.path.expanduser(Path(configs['project_directory']))  # expands '~' in path if necessary
    OUT_DIR = Path(configs['output_directory'])/'summary_statistics'

    # if the directory for the results doesn't exist, create it
    if not os.path.exists(OUT_DIR):
            os.makedirs(OUT_DIR)
    
    icis_facilities = pd.read_csv(Path(configs['shared_data_directory']) / 'icis_facilities.csv', low_memory=False)
    icis_permits = pd.read_csv(Path(configs['shared_data_directory']) / 'icis_permits.csv', low_memory=False)

    epa_flags = pd.read_csv(Path(configs['shared_data_directory']) / 'dmr_integrity_summary_ext_20200908.csv', low_memory=False)
    epa_flags = pd.pivot_table(epa_flags, index='ID', columns=['TEST'], values='COUNT')

    sic_codes = pd.read_csv(Path(configs['shared_data_directory']) / 'npdes_sics.csv', low_memory=False)
    sic_codes['sic_category'] = sic_codes['sic_code'].apply(lambda x: get_sic_category(x))

    ## state lab certification policies
    lab_cert_reqs = pd.read_csv(Path(configs['shared_data_directory']) / 'lab_certification_requirements_clean.csv', low_memory=False)
    #we code "Uncertain" NPDES certification labels as "Yes" to be safe
    lab_cert_reqs['certification_required'] = ["No" if x == 'No' else "Yes" for x in lab_cert_reqs['NPDES cert (nic label)']]
    state_abbrev = pd.read_csv(Path(configs['shared_data_directory']) / 'state_abbreviations.csv')
    lab_cert_reqs = lab_cert_reqs.merge(state_abbrev, left_on = 'Jurisdiction', right_on = 'State')
    lab_cert_reqs['State'] = lab_cert_reqs['Postal Abbr.']
    
    #netDMR users
    users = []
    for f in os.listdir(Path(configs['shared_data_directory']) / 'EPA_netdmr_metadata'/'users'):
        users.append(pd.read_excel(Path(configs['shared_data_directory'])/ 'EPA_netdmr_metadata'/'users'/f, engine='openpyxl'))

    users = pd.concat(users)
    #post labeling of users as 1p vs 3p
    users_coded = pd.read_csv(Path(configs['output_directory'])/'netdmr_users_coded.csv')
    
    #separate out permits and users that are not coded  
    uncoded_users = users_coded[~users_coded['is_3p'].isin(['n', 'y'])]
    uncoded_users['uncoded'] = True
    uncoded_permits = users[users['USER_ID'].isin(uncoded_users['USER_ID'])]['PERMIT_CD'].drop_duplicates()
    
    ###metadata summary statistics:

    #read in netDMR metadata information:
    metadata = []
    for d in tqdm(os.listdir(Path(configs['shared_data_directory']) / 'EPA_netdmr_metadata')):
        if d != 'Other_states' and d not in STATES:
            continue
        if 'user' not in d:
            for f in  os.listdir(Path(configs['shared_data_directory']) / 'EPA_netdmr_metadata'/d):
                metadata.append(pd.read_excel(Path(configs['shared_data_directory']) / 'EPA_netdmr_metadata'/d/f, engine='openpyxl'))
    metadata = pd.concat(metadata)

    #what metadata has different user types submitting it?
    users_filtered = users_coded[users_coded['is_3p'].isin(['y', 'n'])].drop_duplicates()
    metadata_coded = metadata.drop_duplicates().merge(users_filtered[['USER_ID', 'is_3p']], left_on='DMR_SAVED_USER_ID', right_on='USER_ID', how='left', suffixes=['', '_saved']).merge(users_filtered[['USER_ID', 'is_3p']], left_on='DMR_SIGNED_USER_ID', right_on='USER_ID', how='left',suffixes=['_saved', '_signed'])
    metadata_coded['diff_users'] = metadata_coded['DMR_SAVED_USER_ID'] != metadata_coded['DMR_SIGNED_USER_ID']
    metadata_coded['diff_coding'] = metadata_coded['is_3p_saved'] != metadata_coded['is_3p_signed']
    dmrs_diff_submitter_types = metadata_coded['diff_coding'].value_counts()[True]
    pct_dmrs_diff_submitter_types = metadata_coded['diff_coding'].value_counts()[True]/metadata_coded.shape[0]

    #the role of each user type in submit vs. signing of dmrs
    total_users = users_coded['USER_ID'].nunique()
    users_3p = users_coded[(users_coded['is_3p']=='y' )]['USER_ID'].nunique()
    users_3p_signatory = users_coded[(users_coded['is_3p']=='y' )& users_coded['USER_ID'].isin(users[users['ROLE_NAME'] =='Signatory']['USER_ID'])]['USER_ID'].nunique()
    pct_of_3p_users_signatory = users_3p_signatory/users_coded[(users_coded['is_3p']=='y' )]['USER_ID'].nunique()
    user_roles_per_dmr_pct = (metadata_coded.drop_duplicates('DMR_ID')[['is_3p_saved', 'is_3p_signed', 'diff_coding', 'diff_users']].value_counts().rename("pct")/metadata_coded.drop_duplicates('DMR_ID').shape[0]).reset_index()

    #what percent of DMRs with third-party involvement are signed by a first-party user?
    pct_of_3p_dmrs_w_3p_submit_1p_sign = (user_roles_per_dmr_pct[(user_roles_per_dmr_pct['is_3p_saved'] == 'y') & (user_roles_per_dmr_pct['is_3p_signed'] == 'n')]['pct']/\
                                        user_roles_per_dmr_pct[(user_roles_per_dmr_pct['is_3p_saved'] == 'y') | (user_roles_per_dmr_pct['is_3p_signed'] == 'y')]['pct'].sum()).iloc[0]
    #what percent of diff user coding dmrs does the above "normal" situation cover?
    pct_of_diff_users_3p_submit_1p_sign = (user_roles_per_dmr_pct[(user_roles_per_dmr_pct['is_3p_saved'] == 'y') & (user_roles_per_dmr_pct['is_3p_signed'] == 'n')]['pct']/\
                                        user_roles_per_dmr_pct[(user_roles_per_dmr_pct['diff_coding'])]['pct'].sum()).iloc[0]
    
    #what percent of third-party DMRs are signed by a third-party?
    pct_of_3p_dmrs_w_3p_sign = (user_roles_per_dmr_pct[(user_roles_per_dmr_pct['is_3p_signed'] == 'y')]['pct']/\
                                        user_roles_per_dmr_pct[(user_roles_per_dmr_pct['is_3p_saved'] == 'y') | (user_roles_per_dmr_pct['is_3p_signed'] == 'y')]['pct'].sum()).iloc[0]
    
    #what number of active users have DMR submissions?
    number_of_users_on_dmrs = (pd.concat([metadata['DMR_SAVED_USER_ID'], metadata['DMR_SIGNED_USER_ID']]).dropna().astype(int).drop_duplicates().isin(users['USER_ID'])).sum()

    #what number of users are "inactive" but still submit DMRs?
    inactive_submitting_users = (~pd.concat([metadata['DMR_SAVED_USER_ID'], metadata['DMR_SIGNED_USER_ID']]).dropna().astype(int).drop_duplicates().isin(users['USER_ID'])).sum()

    #how many dmrs in the final matrix have different labs?
    multi_lab = 0
    total_dmrs = 0
    dmrs_multi_origin = 0
    for state in configs['states']:
        df = pd.read_csv(Path(configs['output_directory'])/state/'dmrs_accounting_1_10.csv')
        multi_lab += df['dmrs_multi_lab'].iloc[0]
        total_dmrs += df['dmr_matrix'].iloc[0]
        dmrs_multi_origin += df['dmrs_multi_origin'].iloc[0]
    final_multi_lab_dmrs_pct =  multi_lab/total_dmrs 
    final_dmrs_multi_origin_pct = dmrs_multi_origin/total_dmrs
    with open(OUT_DIR/'metadata_statistics.txt', 'w') as f:
        f.write(f'Total dmrs: {metadata_coded.shape[0]:,}\n')
        f.write(f'Total permits: {metadata_coded["PERMIT_CD"].nunique():,}\n')
        f.write(f'DMRs different submitter types: {dmrs_diff_submitter_types:,}({pct_dmrs_diff_submitter_types*100:.2f}%)\n')
        f.write('\n')
        f.write(f'Total users: {total_users:,}\n')
        f.write(f'Third-party users: {users_3p:,} ({users_3p*100/total_users:.2f}%)\n')
        f.write(f'Third-party signatory users: {users_3p_signatory:,} ({pct_of_3p_users_signatory*100:.2f}%)')
        f.write(f'Active users that submit/sign any DMRs: {number_of_users_on_dmrs:,} ({number_of_users_on_dmrs*100/total_users:.2f}%)')
        f.write(f'Inactive users that submit any DMRs: {inactive_submitting_users:,}')
        f.write('\n')
        f.write(f'Percent of third-party DMRs that are third-party submitted and first-party signed: {pct_of_3p_dmrs_w_3p_submit_1p_sign*100:.2f}%')
        f.write(f'Percent of different user type DMRs covered by this case: {pct_of_diff_users_3p_submit_1p_sign*100:.2f}%')
        f.write(f'Percent of third-party DMRs signed by third-party: {pct_of_3p_dmrs_w_3p_sign*100:.2f}%')
        f.write('\n')
        f.write(f'Final DMRs in matrix before pair filters: {total_dmrs:,}')
        f.write(f'Final DMRs with multiple origin types: {dmrs_multi_origin:,} ({final_dmrs_multi_origin_pct *100:.2f}%)')
        f.write(f'Final DMRs with multiple third-parties: {multi_lab:,} ({final_multi_lab_dmrs_pct *100:.2f}%)')

    ## Null value DMR submission stats:
    permits_not_submitting_values = []
    for f in tqdm(os.listdir(Path(configs['shared_data_directory'])/"Oct2023-ICIS-NPDES")):
        if f.split('_')[0] not in STATES:
            continue
        df = pd.read_csv(Path(configs['shared_data_directory'])/"Oct2023-ICIS-NPDES"/f,
                        usecols=['npdes_permit_id',  'monitoring_period_end_date', 'monitoring_location_code','nmbr_of_report', 'perm_feature_nmbr',
                'perm_feature_type_code','nmbr_of_submission', 'dmr_value_nmbr', 'nodi_code'],
                        )[['npdes_permit_id', 'monitoring_period_end_date', 'monitoring_location_code','nmbr_of_report', 'perm_feature_nmbr',
                'perm_feature_type_code','nmbr_of_submission', 'dmr_value_nmbr', 'nodi_code']].drop_duplicates()
        df['monitoring_period_end_date'] = pd.to_datetime(df['monitoring_period_end_date'], format="%Y-%m-%d %H:%M:%S", errors='coerce').dt.date
        df['is_na'] = pd.isna(df['dmr_value_nmbr'])|(~pd.isna(df['nodi_code']))
        df['value_param'] = (~df['is_na']) &(df['dmr_value_nmbr'] >0)
        df = df[(df['monitoring_period_end_date'] >= dt.date(2016, 12, 21))&
                (df['monitoring_period_end_date'] <= dt.date(2020, 12, 31))]
        p = df.groupby(['npdes_permit_id','monitoring_period_end_date', 'monitoring_location_code','nmbr_of_report', 'perm_feature_nmbr',
                'perm_feature_type_code','nmbr_of_submission']).agg({'is_na':'all', 'value_param':'sum'}).reset_index().rename({'is_na':'na_dmr', 'value_param':'value_params'}, axis=1)
        permits_not_submitting_values.append(p.groupby('npdes_permit_id').agg({'nmbr_of_report': 'count', 'na_dmr':'sum', 'value_params':'mean'}).reset_index().rename({'nmbr_of_report':'n_dmrs'}, axis=1))
    permits_not_submitting_values = pd.concat(permits_not_submitting_values)
    total_permits_submitting_dmrs = permits_not_submitting_values.shape[0]
    
    #how many DMRs have all Null values?
    all_null_dmrs = permits_not_submitting_values['na_dmr'].sum()
    pct_all_null_dmrs = all_null_dmrs/permits_not_submitting_values['n_dmrs'].sum()

    #how many permits submit DMRs with only Null values?
    permits_all_dmrs_no_values = (permits_not_submitting_values['n_dmrs'] == permits_not_submitting_values['na_dmr']).sum() 
    pct_permits_all_dmrs_no_values = permits_all_dmrs_no_values/total_permits_submitting_dmrs

    permits_majority_no_values = ((permits_not_submitting_values['na_dmr']/permits_not_submitting_values['n_dmrs']) > 0.5).sum()
    pct_permits_majority_no_values = permits_majority_no_values/total_permits_submitting_dmrs

    permits_submitting_any_no_values = ((permits_not_submitting_values['na_dmr']/permits_not_submitting_values['n_dmrs']) > 0).sum()
    pct_permits_submitting_any_no_values = permits_submitting_any_no_values/total_permits_submitting_dmrs
    with open(Path(configs['output_directory'])/'summary_statistics'/'null_value_DMR_stats.txt', 'w') as f:
        f.write(f'Total dmrs: {permits_not_submitting_values["n_dmrs"].sum():,}\n')
        f.write(f'DMRs with all Null values: {all_null_dmrs:,} ({pct_all_null_dmrs*100:.2f}%)')
        f.write('\n')
        f.write(f'Permits submitting DMRs: {total_permits_submitting_dmrs:,}\n')
        f.write(f'Permits submitting 100% all Null DMRs: {permits_all_dmrs_no_values:,}({pct_permits_all_dmrs_no_values*100:.2f}%)\n')
        f.write(f'Permits submitting >50% all Null DMRs: {permits_majority_no_values:,}({pct_permits_majority_no_values*100:.2f}%)\n')
        f.write(f'Permits submitting >0% all Null DMRs: {permits_submitting_any_no_values:,}({pct_permits_submitting_any_no_values*100:.2f}%)\n')

### post-filtering DMR statistics:
    import warnings
    warnings.simplefilter(action='ignore', category=FutureWarning)
    all_permits = None
    all_states_permit_level_separate = None
    all_states_permit_level_weighted_3p = None
    all_params_and_digits = None

    n_DMRs_preelectronic = 0
    n_DMRs = 0

    i = 1
    out_file = configs['dmr_matrix_fn']
    account_file = configs['dmr_account_file']

    ### comparison group descriptive stats:
    group1_pairs =  pd.read_sql(f"""
    WITH g2_permits AS (
        select distinct npdes_permit_id 
        from group2_{configs['group_results_name']})
    select count(*) as pair_count,
            count(distinct g1.npdes_permit_id) as permit_count
            FROM group1_{configs['group_results_name']} g1
            left join group1_{configs['group_mped_diff']} diff on g1.combid = diff.combid
            left join g2_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
            left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
            WHERE (diff.same_period = 1 or diff.one_period = 1)
            and g1.n_shared_params >=  {configs['min_shared_params']} 
            and g1.prop_params_shared >= {configs['prop_shared_params']}
            and g2.npdes_permit_id is null
            and up.npdes_permit_id is null;""", con=engine)
    group2_pairs = pd.read_sql(f"""
    WITH g1_permits AS (
        select distinct npdes_permit_id 
        from group1_{configs['group_results_name']})
    select count(distinct g1.combid) as pair_count,
            count(distinct g1.npdes_permit_id) as permit_count
            FROM group2_{configs['group_results_name']} g1
            left join group2_{configs['group_mped_diff']} diff on g1.combid = diff.combid
            left join g1_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
            left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
            WHERE (diff.same_period = 1 or diff.one_period = 1)
            and g1.n_shared_params >=  {configs['min_shared_params']} 
            and g1.prop_params_shared >= {configs['prop_shared_params']}
            and g2.npdes_permit_id is null
            and up.npdes_permit_id is null;""", con=engine)
    
    mixed_pairs = pd.read_sql(f"""
    WITH  g2_permits AS (
            select distinct npdes_permit_id
            from group2_{configs['group_results_name']})
    select count(distinct g1.combid) as pair_count
            FROM group1_{configs['group_results_name']} g1
            left join group1_{configs['group_mped_diff']} diff on g1.combid = diff.combid
            left join g2_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
            left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
            WHERE (diff.same_period = 1 or diff.one_period = 1)
            and g1.n_shared_params >=  {configs['min_shared_params']} 
            and g1.prop_params_shared >= {configs['prop_shared_params']} 
            and g2.npdes_permit_id is null
            and up.npdes_permit_id is null;""", con=engine)\
                   + pd.read_sql(f"""
    WITH  g1_permits AS (
            select distinct npdes_permit_id
            from group1_{configs['group_results_name']})
    select count(distinct g1.combid) as pair_count
            FROM group2_{configs['group_results_name']} g1
            left join group2_{configs['group_mped_diff']} diff on g1.combid = diff.combid
            left join g1_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
            left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
            WHERE (diff.same_period = 1 or diff.one_period = 1)
            and g1.n_shared_params >=  {configs['min_shared_params']} 
            and g1.prop_params_shared >= {configs['prop_shared_params']} 
            and g2.npdes_permit_id is null
            and up.npdes_permit_id is null;""", con=engine)
    
    mixed_permit_count = pd.read_sql(f"""
    select count(distinct mixed.npdes_permit_id) permit_count from 
	(select g1.npdes_permit_id
	from group2_{configs['group_results_name']} g1
        left join group2_{configs['group_mped_diff']} diff on g1.combid = diff.combid
        left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
        WHERE (diff.same_period = 1 or diff.one_period = 1)
        and g1.n_shared_params >= 5 
        and g1.prop_params_shared >= 0.6 
        and up.npdes_permit_id is null
	INTERSECT
	select g1.npdes_permit_id
	from group1_{configs['group_results_name']} g1
        left join group1_{configs['group_mped_diff']} diff on g1.combid = diff.combid
        left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
        WHERE (diff.same_period = 1 or diff.one_period = 1)
        and g1.n_shared_params >= 5 
        and g1.prop_params_shared >= 0.6 
        and up.npdes_permit_id is null) mixed; """, con=engine)
    
    group1_dmrs = pd.read_sql(f"""
    WITH    g2_permits AS (
        select distinct npdes_permit_id 
        from group2_{configs['group_results_name']})
    select count(*) as dmr_count
    from (select g1.rowid
            FROM group1_{configs['group_results_name']} g1
            left join group1_{configs['group_mped_diff']} diff on g1.combid = diff.combid
            left join g2_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
            left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
            WHERE (diff.same_period = 1 or diff.one_period = 1)
            and g1.n_shared_params >=  {configs['min_shared_params']} 
            and g1.prop_params_shared >= {configs['prop_shared_params']}
            and g2.npdes_permit_id is null
            and up.npdes_permit_id is null
    union
        select g1.similar_rowid
            FROM group1_{configs['group_results_name']} g1
            left join group1_{configs['group_mped_diff']} diff on g1.combid = diff.combid
            left join g2_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
            left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
            WHERE (diff.same_period = 1 or diff.one_period = 1)
            and g1.n_shared_params >=  {configs['min_shared_params']} 
            and g1.prop_params_shared >= {configs['prop_shared_params']} 
            and g2.npdes_permit_id is null
            and up.npdes_permit_id is null) u;""", con=engine)
       
    group2_dmrs = pd.read_sql(f"""
    WITH  g1_permits AS (
            select distinct npdes_permit_id 
            from group1_{configs['group_results_name']})
    select count(*) as dmr_count
    from (select g1.rowid
            FROM group2_{configs['group_results_name']} g1
            left join group1_{configs['group_mped_diff']} diff on g1.combid = diff.combid
            left join g1_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
            left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
            WHERE (diff.same_period = 1 or diff.one_period = 1)
            and g1.n_shared_params >=  {configs['min_shared_params']} 
            and g1.prop_params_shared >= {configs['prop_shared_params']} 
            and g2.npdes_permit_id is null
            and up.npdes_permit_id is null
    union
        select g1.similar_rowid
            FROM group2_{configs['group_results_name']} g1
            left join group1_{configs['group_mped_diff']} diff on g1.combid = diff.combid
            left join g1_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
            left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
            WHERE (diff.same_period = 1 or diff.one_period = 1)
            and g1.n_shared_params >= {configs['min_shared_params']}
            and g1.prop_params_shared >= {configs['prop_shared_params']}
            and g2.npdes_permit_id is null
            and up.npdes_permit_id is null) u;""", con=engine)
    
    mixed_dmrs = pd.read_sql(f"""
    WITH    g2_permits AS (
        select distinct npdes_permit_id 
        from group2_{configs['group_results_name']})
    select count(*) as dmr_count
    from (select g1.rowid
            FROM group1_{configs['group_results_name']} g1
            left join group1_{configs['group_mped_diff']} diff on g1.combid = diff.combid
            left join g2_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
            left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
            WHERE (diff.same_period = 1 or diff.one_period = 1)
            and g1.n_shared_params >=  {configs['min_shared_params']} 
            and g1.prop_params_shared >= {configs['prop_shared_params']}
            and g2.npdes_permit_id is not null
            and up.npdes_permit_id is null
    union
        select g1.similar_rowid
            FROM group1_{configs['group_results_name']} g1
            left join group1_{configs['group_mped_diff']} diff on g1.combid = diff.combid
            left join g2_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
            left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
            WHERE (diff.same_period = 1 or diff.one_period = 1)
            and g1.n_shared_params >=  {configs['min_shared_params']} 
            and g1.prop_params_shared >= {configs['prop_shared_params']} 
            and g2.npdes_permit_id is not null
            and up.npdes_permit_id is null) u;""", con=engine)\
    + pd.read_sql(f"""
    WITH  g1_permits AS (
            select distinct npdes_permit_id 
            from group1_{configs['group_results_name']})
    select count(*) as dmr_count
    from (select g1.rowid
            FROM group2_{configs['group_results_name']} g1
            left join group2_{configs['group_mped_diff']} diff on g1.combid = diff.combid
            left join g1_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
            left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
            WHERE (diff.same_period = 1 or diff.one_period = 1)
            and g1.n_shared_params >=  {configs['min_shared_params']} 
            and g1.prop_params_shared >= {configs['prop_shared_params']} 
            and g2.npdes_permit_id is not null
            and up.npdes_permit_id is null
    union
        select g1.similar_rowid
            FROM group2_{configs['group_results_name']} g1
            left join group2_{configs['group_mped_diff']} diff on g1.combid = diff.combid
            left join g1_permits g2 on g1.npdes_permit_id = g2.npdes_permit_id
            left join {configs['uncertain_permits_table']} up on up.npdes_permit_id = g1.npdes_permit_id
            WHERE (diff.same_period = 1 or diff.one_period = 1)
            and g1.n_shared_params >= {configs['min_shared_params']}
            and g1.prop_params_shared >= {configs['prop_shared_params']}
            and g2.npdes_permit_id is not null
            and up.npdes_permit_id is null) u;""", con=engine) 
    with open(Path(configs['output_directory'])/'summary_statistics'/'comparison_group_sizes.txt', 'w') as f:
        f.write(f'First-party permits: {group1_pairs["permit_count"].sum():,}\n')
        f.write(f'Third-party permits: {group2_pairs["permit_count"].sum():,}\n')
        f.write(f'Mixed source permits: {mixed_permit_count["permit_count"].sum():,}\n')
        f.write(f'Total permits: {group1_pairs["permit_count"].sum()+group2_pairs["permit_count"].sum()+mixed_permit_count["permit_count"].sum():,}\n')
        f.write(f'First-party dmrs: {group1_dmrs["dmr_count"].sum():,}\n')
        f.write(f'Third-party dmrs: {group2_dmrs["dmr_count"].sum():,}\n')
        f.write(f'Mixed source dmrs: {mixed_dmrs["dmr_count"].sum():,}\n')
        f.write(f'Total dmrs: {group1_dmrs["dmr_count"].sum()+group2_dmrs["dmr_count"].sum()+mixed_dmrs["dmr_count"].sum():,}\n')
        f.write(f'First-party pairs: {group1_pairs["pair_count"].sum():,}\n')
        f.write(f'Third-party pairs: {group2_pairs["pair_count"].sum():,}\n')
        f.write(f'Mixed source pairs: {mixed_pairs["pair_count"].sum():,}\n')
        f.write(f'Total pairs: {group1_pairs["pair_count"].sum()+group2_pairs["pair_count"].sum()+mixed_pairs["pair_count"].sum():,}\n')
        
    #this limits the dmr matrix to the rows that are in any valid pair 
    dmr_matrix = pd.read_sql(f"""
                                with g1 as (
                                        select res.rowid as rowid
                                        from group1_{configs['group_results_name']} res
                                        left join group1_{configs['group_mped_diff']} diff on res.combid=diff.combid
                                        where (diff.same_period = 1 or diff.one_period = 1) 
                                            and res.n_shared_params >= {configs['min_shared_params']} 
                                            and res.prop_params_shared >= {configs['prop_shared_params']} 
                                        union
                                        select res.similar_rowid as rowid
                                        from group1_{configs['group_results_name']} res
                                        left join group1_{configs['group_mped_diff']} diff on res.combid=diff.combid
                                        where (diff.same_period = 1 or diff.one_period = 1) 
                                            and res.n_shared_params >= {configs['min_shared_params']} 
                                            and res.prop_params_shared >= {configs['prop_shared_params']} 
                                        ),
                                        g2 as (
                                        select res.rowid as rowid
                                        from group2_{configs['group_results_name']} res
                                        left join group2_{configs['group_mped_diff']} diff on res.combid=diff.combid
                                        where (diff.same_period = 1 or diff.one_period = 1) 
                                            and res.n_shared_params >= {configs['min_shared_params']} 
                                            and res.prop_params_shared >= {configs['prop_shared_params']} 
                                        union
                                        select res.similar_rowid as rowid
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
    
    dmr_matrix['monitoring_period_end_date'] = [pd.to_datetime(x, errors='coerce') for x in dmr_matrix['monitoring_period_end_date']]
        #             pd.read_csv(Path(configs['output_directory'])/state/out_file,
        #                         low_memory=False,
        #                         parse_dates=['MONITORING_PERIOD_END_DATE'],
        #                         date_parser=lambda x: pd.to_datetime(x, errors='coerce'))
    dmr_matrix = dmr_matrix[~dmr_matrix['npdes_permit_id'].isin(uncoded_permits)]
    # if dmr_matrix.shape[0] == 0: 
    #     print("STATE",state, "does not have any rows read in")
    #     break
        #deduplicates any duplicate issues with dmr_submission_id, identification_source
    print('Permits: 1p, 3p, other', dmr_matrix[dmr_matrix['submission_origin']=='Permittee'].drop_duplicates('npdes_permit_id').shape[0],
          dmr_matrix[dmr_matrix['submission_origin']=='Lab'].drop_duplicates('npdes_permit_id').shape[0])

    # dmr_matrix = dmr_matrix.sort_values(['dmr_submission_id', 'identification_source'],
    #                                     ascending= True, na_position='last')\
    #                         .drop_duplicates('rowid', keep='first')
    n_DMRs_preelectronic += len(dmr_matrix)
        # filter to DMRs after electronic reporting requirement kicked in
    if len(dmr_matrix) == 0:
        print("No DMRs left after filtering to matched pairs. Not creating summary stats.")
        return
    dmr_matrix = dmr_matrix[dmr_matrix['monitoring_period_end_date'] > pd.to_datetime('2015-12-21')]
    n_DMRs += len(dmr_matrix)

    print('Permits: 1p, 3p, other', dmr_matrix[dmr_matrix['submission_origin']=='Permittee'].drop_duplicates('npdes_permit_id').shape[0], 
          dmr_matrix[dmr_matrix['submission_origin']=='Lab'].drop_duplicates('npdes_permit_id').shape[0])
    # Per permit, get breakdown of submissions by first vs. third parties.
    permits_by_submission_origin = dmr_matrix.groupby(['npdes_permit_id', 'submission_origin'])
    # per permit & submission origin: get # of submissions and # of distinct sources of third-party submissions
    permits_by_submission_origin = permits_by_submission_origin.agg(n_submissions = ('submission_origin', 'size'),
                                                                    n_3p = ('lab_name', 'nunique'))
    # pivot data from long to wide: one permit per row, w/submission count and source count columns for a) permittee and b) third-party submissions
    permits_by_submission_origin = pd.pivot_table(permits_by_submission_origin, index='npdes_permit_id', columns=['submission_origin'], values=['n_submissions', 'n_3p'])
    permits_by_submission_origin.columns = ["_".join(a) for a in permits_by_submission_origin.columns.to_flat_index()]
    if 'n_3p_Lab' not in permits_by_submission_origin.columns:
        permits_by_submission_origin['n_3p_Lab'] = 0
    if 'n_submissions_Lab' not in permits_by_submission_origin.columns:
        permits_by_submission_origin['n_submissions_Lab'] = 0
    if 'n_submissions_Permittee' not in permits_by_submission_origin.columns:
        permits_by_submission_origin['n_submissions_Permittee'] = 0
    # tidy up columns and get percentage of submissions by third parties
    permits_by_submission_origin = permits_by_submission_origin.fillna(value={'n_3p_Lab': 0, 'n_submissions_Lab': 0, 'n_submissions_Permittee': 0})
    permits_by_submission_origin['prop_3p'] = permits_by_submission_origin.n_submissions_Lab/(permits_by_submission_origin.n_submissions_Lab + permits_by_submission_origin.n_submissions_Permittee)
    permits_by_submission_origin.drop(columns=['n_3p_Permittee'], inplace=True)
    permits_by_submission_origin = permits_by_submission_origin[['n_submissions_Permittee', 'n_submissions_Lab', 'n_3p_Lab', 'prop_3p']]

    permits_by_id_source = dmr_matrix.groupby(['npdes_permit_id'])
    permits_by_id_source = permits_by_id_source.agg(n_labeled = ('identification_source', lambda x: sum(x == 'Manually coded at least one user')),
                                                                    n_user_assumed_metadata_present = ('identification_source', lambda x: sum(x == 'Uncoded single-permit users')),
                                                                    n_first_party_permit_no_metadata = ('identification_source', lambda x: sum(x == 'First-party-only NetDMR permit')))

    permits_by_id_source['prop_labeled'] = permits_by_id_source.n_labeled/(permits_by_id_source.n_labeled + permits_by_id_source.n_user_assumed_metadata_present+permits_by_id_source.n_first_party_permit_no_metadata)
    permits_by_id_source['prop_assumed'] = (permits_by_id_source.n_user_assumed_metadata_present+permits_by_id_source.n_first_party_permit_no_metadata)/(permits_by_id_source.n_labeled + permits_by_id_source.n_user_assumed_metadata_present+permits_by_id_source.n_first_party_permit_no_metadata)
    permits_by_id_source['prop_no_metadata'] = permits_by_id_source.n_first_party_permit_no_metadata/(permits_by_id_source.n_labeled + permits_by_id_source.n_user_assumed_metadata_present+permits_by_id_source.n_first_party_permit_no_metadata)
    
    permits_by_id_source = permits_by_id_source.merge(permits_by_submission_origin.reset_index()[['npdes_permit_id', 'prop_3p']], on='npdes_permit_id')
    permits_by_id_source['3p_group'] = ['First-party' if x == 0 else 'Third-party' if x == 1 else 'Mixed' for x in permits_by_id_source['prop_3p']]
    permits_by_id_source = permits_by_id_source.groupby('3p_group').agg({'npdes_permit_id':'size', 
                                                  'prop_labeled': 'mean', 
                                                  'prop_assumed':'mean', 
                                                  'prop_no_metadata':'mean'})
    permits_by_id_source.to_csv(OUT_DIR/'permit_identification_sources_by_group.csv')
    # Per-permit summary statistics re: DMR submissions.
    permits = dmr_matrix.groupby(['npdes_permit_id'])
    # statistics at the permit level
    permits = permits.agg(n_features = ('perm_feature_nmbr', 'nunique'),
                            n_locations = ('monitoring_location_code', 'nunique'),
                            n_value_parameters = ('n_value_params', 'max'),
                            mean_n_NaN = ('n_na_params', 'mean'),
                            mean_n_submissions = ('nmbr_of_submission', 'mean'),
                            reporting_frequency = ('nmbr_of_report', 'min'),  # highest frequency at which they're submitting
                            n_reporting_frequencies = ('nmbr_of_report', 'nunique'),  # number of different reporting frequencies
                            n_DMRs = ('npdes_permit_id', 'size'),  # number of rows = number of DMRs
                            major_minor = ('major_permit_flag', 'max'),  # will be 1 if any of rows are flagged as major
                            general_individual = ('general_permit_flag', 'max'),
                            wastewater_permit_flag = ('wastewater_permit_flag', 'max'),
                            stormwater_permit_flag = ('stormwater_permit_flag', 'max'),
                            n_DMRs_3p = ('submission_origin', lambda x: sum(x=='Lab'))).reset_index()
    permits['major_minor'] = np.where(permits['major_minor'] == 1, 'Major', 'Minor')
    permits['permit_type'] = np.where(permits['general_individual'] == 1, 'General permit', 'Individual permit')
    permits['wastewater'] = np.where(permits['wastewater_permit_flag'] == 1, 'yes', 'no')
    permits['stormwater'] = np.where(permits['stormwater_permit_flag'] == 1, 'yes', 'no')
    #permits = permits.merge(dmr_matrix[dmr_matrix['submission_origin'] == 'Lab'].groupby(['npdes_permit_id']).agg(n_DMRs_3p=('npdes_permit_id', 'size')), how='left', on='npdes_permit_id')
    #permits = permits.fillna(value={'n_DMRs_3p': 0})
    permits['prop_3p'] = permits.n_DMRs_3p/permits.n_DMRs
    # origin of submissions for that permit (based on cutoff for what constitutes a "third-party user")
    permits['majority_submission_origin'] = np.where(permits['prop_3p'] >= 0.5, 'Lab', 'Permittee')
    permits['submission_source'] = ['First-party' if x == 0 else 'Third-party' if x ==1 else 'Mixed' for x in permits['prop_3p']]
    # join w/facilities, EPA flags, and SIC codes data
    permits = permits.merge(icis_facilities, how='left', left_on='npdes_permit_id', right_on='npdes_permit_id')
    permits = permits.merge(epa_flags, how='left', left_on='npdes_permit_id', right_on='ID')
    #permits['permit_state'] = np.where(permits['permit_state'].isin(top_states), permits['permit_state'], 'Other')
    permits = permits[['npdes_permit_id',  # keep only columns we want
                        'n_features',
                        'n_locations',
                        'n_value_parameters',
                        'mean_n_NaN',
                        'mean_n_submissions',
                        'reporting_frequency',
                        'n_reporting_frequencies',
                        'n_DMRs',
                        'prop_3p',
                        'majority_submission_origin',
                        'major_minor',
                        'permit_type',
                        'wastewater',
                        'stormwater',
                        # EPA tests
                        'deleted_e90_test',
                        'limit_crowding_test',
                        'repeated_dmr_test',
                        'permit_state',
                        'submission_source']]
    permits.rename(columns={'deleted_e90_test': 'deleted_e90',
                            'limit_crowding_test': 'limit_crowding',
                            'repeated_dmr_test': 'repeated_dmr_epa',
                            'permit_state': 'state'}, inplace=True)
    # add state-specific permit-level stats to multi-state table
    if all_permits is None:
        all_permits = permits
    else:   
        all_permits = pd.concat([all_permits, permits])
    # merge in state lab certification requirements
    all_permits = all_permits.merge(lab_cert_reqs, left_on= 'state', right_on = 'State')

    facility_permit_linkage = icis_facilities[['npdes_permit_id', 'facility_uin']]
    dmr_matrix_by_facility = dmr_matrix.merge(facility_permit_linkage, how='left', left_on='npdes_permit_id', right_on='npdes_permit_id')
    dmr_matrix_by_facility.drop(columns=['npdes_permit_id'], inplace=True)
    #State-level summary statistics across permits.
    state_row = pd.DataFrame()
    # for each permit within the state, get stats - so we'll do stats across permits
    permit_level_dmr_stats = dmr_matrix.groupby(['npdes_permit_id']).agg(n_value_parameters = ('n_value_params', 'mean'),  # number of non-NA params.
                                                                        n_tot_parameters = ('n_params', 'mean'),  # total number of params.
                                                                        permit_state = ('permit_state', 'first'),
                                                                        n_dmrs = ('npdes_permit_id', 'size'),
                                                                        n_features = ('perm_feature_nmbr', 'nunique')
                                                                        ).reset_index()
    permit_level_dmr_stats = permit_level_dmr_stats.merge(permits[['npdes_permit_id','n_DMRs', 'prop_3p', 'majority_submission_origin']], how='left', on='npdes_permit_id')#.rename(columns={'majority_submission_origin': 'permit_uses_3p'})
    #version of the table where the question is:
    # does the permit use a third party majority of the time?
    permit_level_dmr_stats['permit_all_3p'] = np.where(permit_level_dmr_stats['prop_3p'] == 1, True, False)
    permit_level_dmr_stats['permit_all_1p'] = np.where(permit_level_dmr_stats['prop_3p'] == 0, True, False)
    permit_level_dmr_stats['permit_mixed'] = np.where((permit_level_dmr_stats['prop_3p'] < 1)&(permit_level_dmr_stats['prop_3p'] > 0), True, False)

    # weighting each permit equally, using each permit having any lab as 3p flag, using any 1p as 1p flag
    for state in tqdm(STATES+['Nationwide']):
        state_row = pd.DataFrame()  
        if state == 'Nationwide':
            state_permit_level_stats = permit_level_dmr_stats
        else:
            state_permit_level_stats = permit_level_dmr_stats[permit_level_dmr_stats['permit_state'] == state]
        state_row['state'] = [state]
        state_row['n_permits'] = [len(pd.unique(state_permit_level_stats['npdes_permit_id']))]
        state_row['n_use_3p'] = [int(len(pd.unique(state_permit_level_stats[state_permit_level_stats['permit_all_3p']]['npdes_permit_id'])))]
        state_row['n_use_1p'] = [len(pd.unique(state_permit_level_stats[state_permit_level_stats['permit_all_1p']]['npdes_permit_id']))]
        state_row['n_mixed'] = [len(pd.unique(state_permit_level_stats[state_permit_level_stats['permit_mixed']]['npdes_permit_id']))]

        state_row['n_mixed_weighted'] = [(state_permit_level_stats['permit_mixed']*state_permit_level_stats['prop_3p']).sum()]
        state_row['prop_use_3p'] = [float((state_row.n_use_3p+state_row.n_mixed_weighted)/state_row.n_permits)]
        
        state_row['mean_non_NA_parameters'] = [state_permit_level_stats['n_value_parameters'].mean()]
        state_row['sd_non_NA_parameters'] = [state_permit_level_stats['n_value_parameters'].std()]
        state_row['max_non_NA_parameters'] = [state_permit_level_stats['n_value_parameters'].max()]
        state_row['min_non_NA_parameters'] = [state_permit_level_stats['n_value_parameters'].min()]
        state_row['mean_non_NA_parameters_3p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_3p']]['n_value_parameters'].mean()]
        state_row['sd_non_NA_parameters_3p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_3p']]['n_value_parameters'].std()]
        state_row['max_non_NA_parameters_3p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_3p']]['n_value_parameters'].max()]
        state_row['min_non_NA_parameters_3p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_3p']]['n_value_parameters'].min()]
        state_row['mean_non_NA_parameters_1p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_1p']]['n_value_parameters'].mean()]
        state_row['sd_non_NA_parameters_1p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_1p']]['n_value_parameters'].std()]
        state_row['max_non_NA_parameters_1p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_1p']]['n_value_parameters'].max()]
        state_row['min_non_NA_parameters_1p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_1p']]['n_value_parameters'].min()]
        state_row['mean_non_NA_parameters_mixed'] = [state_permit_level_stats[state_permit_level_stats['permit_mixed']]['n_value_parameters'].mean()]
        state_row['sd_non_NA_parameters_mixed'] = [state_permit_level_stats[state_permit_level_stats['permit_mixed']]['n_value_parameters'].std()]
        state_row['max_non_NA_parameters_mixed'] = [state_permit_level_stats[state_permit_level_stats['permit_mixed']]['n_value_parameters'].max()]
        state_row['min_non_NA_parameters_mixed'] = [state_permit_level_stats[state_permit_level_stats['permit_mixed']]['n_value_parameters'].min()]
        state_row['mean_n_DMRs'] = [state_permit_level_stats['n_dmrs'].mean()]
        state_row['sd_n_DMRs'] = [state_permit_level_stats['n_dmrs'].std()]
        state_row['mean_n_DMRs_3p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_3p']]['n_dmrs'].mean()]
        state_row['sd_n_DMRs_3p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_3p']]['n_dmrs'].std()]
        state_row['mean_n_DMRs_1p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_1p']]['n_dmrs'].mean()]
        state_row['sd_n_DMRs_1p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_1p']]['n_dmrs'].std()]
        state_row['mean_n_DMRs_mixed'] = [state_permit_level_stats[state_permit_level_stats['permit_mixed']]['n_dmrs'].mean()]
        state_row['sd_n_DMRs_mixed'] = [state_permit_level_stats[state_permit_level_stats['permit_mixed']]['n_dmrs'].std()]
        
        state_row['mean_n_features'] = [state_permit_level_stats['n_features'].mean()]
        state_row['sd_n_features'] = [state_permit_level_stats['n_features'].std()]
        state_row['mean_n_features_3p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_3p']]['n_features'].mean()]
        state_row['sd_n_features_3p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_3p']]['n_features'].std()]
        state_row['mean_n_features_1p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_1p']]['n_features'].mean()]
        state_row['sd_n_features_1p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_1p']]['n_features'].std()]
        state_row['mean_n_features_mixed'] = [state_permit_level_stats[state_permit_level_stats['permit_mixed']]['n_features'].mean()]
        state_row['sd_n_features_mixed'] = [state_permit_level_stats[state_permit_level_stats['permit_mixed']]['n_features'].std()]
       
        # add state-level stats to multi-state table
        if all_states_permit_level_separate is None:
            all_states_permit_level_separate = state_row
        else:   
            all_states_permit_level_separate = pd.concat([all_states_permit_level_separate, state_row])

        #version of the table where permits may be in both columns, weighted by how often they use a third party 
        # weighting each permit equally in the following statistics
        state_row_weighted = pd.DataFrame()
        state_row_weighted['state'] = [state]
        state_row_weighted['n_permits'] = [len(pd.unique(state_permit_level_stats['npdes_permit_id']))]
        state_row_weighted['n_use_1p'] = [sum(1-state_permit_level_stats['prop_3p'])]
        state_row_weighted['n_use_3p'] = [sum(state_permit_level_stats['prop_3p'])]
        state_row_weighted['prop_use_3p'] = [float(state_row_weighted.n_use_3p/state_row_weighted.n_permits)]
        state_row_weighted['mean_non_NA_parameters'] = [state_permit_level_stats['n_value_parameters'].mean()]
        state_row_weighted['sd_non_NA_parameters'] = [state_permit_level_stats['n_value_parameters'].std()]
        state_row_weighted['max_non_NA_parameters'] = [state_permit_level_stats['n_value_parameters'].max()]
        state_row_weighted['min_non_NA_parameters'] = [state_permit_level_stats['n_value_parameters'].min()]
        state_row_weighted['mean_non_NA_parameters_3p'] = [ws.DescrStatsW(state_permit_level_stats['n_value_parameters'], weights=state_permit_level_stats['prop_3p']).mean]
        state_row_weighted['sd_non_NA_parameters_3p'] = [ws.DescrStatsW(state_permit_level_stats['n_value_parameters'], weights=state_permit_level_stats['prop_3p']).std]
        state_row_weighted['max_non_NA_parameters_3p'] = [state_permit_level_stats[state_permit_level_stats['prop_3p']>0]['n_value_parameters'].max()]
        state_row_weighted['min_non_NA_parameters_3p'] = [state_permit_level_stats[state_permit_level_stats['prop_3p']>0]['n_value_parameters'].min()]
        state_row_weighted['mean_non_NA_parameters_1p'] = [ws.DescrStatsW(state_permit_level_stats['n_value_parameters'], weights=(1-state_permit_level_stats['prop_3p'])).mean]
        state_row_weighted['sd_non_NA_parameters_1p'] = [ws.DescrStatsW(state_permit_level_stats['n_value_parameters'], weights=(1-state_permit_level_stats['prop_3p'])).std]
        state_row_weighted['max_non_NA_parameters_1p'] = [state_permit_level_stats[state_permit_level_stats['prop_3p']<1]['n_value_parameters'].max()]
        state_row_weighted['min_non_NA_parameters_1p'] = [state_permit_level_stats[state_permit_level_stats['prop_3p']<1]['n_value_parameters'].min()]
        # add state-level stats to multi-state table
        if all_states_permit_level_weighted_3p is None:
            all_states_permit_level_weighted_3p = state_row_weighted
        else:   
            all_states_permit_level_weighted_3p = pd.concat([all_states_permit_level_weighted_3p, state_row_weighted])
    # DMR-level statistics.
    params_and_digits = dmr_matrix[['n_params', 'n_value_params', 'ttl_n_digits']]
    if all_params_and_digits is None:
        all_params_and_digits = params_and_digits
    else:   
        all_params_and_digits = pd.concat([all_params_and_digits, params_and_digits])
    


    all_permits.reset_index(inplace=True, drop=True)

    all_states_permit_level_separate.reset_index(inplace=True, drop=True)
    all_states_permit_level_weighted_3p.reset_index(inplace=True, drop=True)

    #merge in lab certification requirements:
    all_states_permit_level_separate = all_states_permit_level_separate.merge(lab_cert_reqs, left_on= 'state', right_on = 'State')
    all_states_permit_level_weighted_3p = all_states_permit_level_weighted_3p.merge(lab_cert_reqs, left_on= 'state', right_on = 'State')

    with open(OUT_DIR/'parameter_per_dmr_stats.txt', 'w') as f:
        f.write(f'Mean (median) number of parameters per DMR: {all_params_and_digits["n_params"].mean()} ({all_params_and_digits["n_params"].median()})')
        f.write(f'Mean (median) number of unfiltered parameters per DMR: {all_params_and_digits["n_value_params"].mean()} ({all_params_and_digits["n_value_params"].median()})')
        f.write(f'Mean (median) number of unfiltered digits per DMR: {all_params_and_digits["ttl_n_digits"].mean()} ({all_params_and_digits["ttl_n_digits"].median()})')

    #plot proportion of dmrs from each permit from a third-party:
    sns.histplot(data=permits_by_submission_origin,
             x='prop_3p',
             bins=25,
             linewidth = 0)
    plt.xlabel('Proportion of DMRs Submitted by Third Party')
    plt.ylabel('Number of Permits')
    plt.savefig(OUT_DIR/ 'pct_third-party_histogram.png', bbox_inches='tight')
    plt.savefig(OUT_DIR/ 'pct_third-party_histogram.pdf')

    plt.xlim(0.05, 0.95)
    plt.ylim(0, 250)
    plt.savefig(OUT_DIR/ 'pct_third-party_histogram_zoomed.png', bbox_inches='tight')
    plt.savefig(OUT_DIR/ 'pct_third-party_histogram_zoomed.pdf')

    with open(OUT_DIR/'permit_third-party_submission_proportion_stats.txt', 'w') as f:
        total_permits = len(permits_by_submission_origin)
        f.write(f'Permits in final data: {total_permits:,}\n')
        f.write(f'Total DMRs in final data: {int(permits_by_submission_origin['n_submissions_Permittee'].sum()+permits_by_submission_origin['n_submissions_Permittee'].sum()):,}\n')
        f.write(f'First-party DMRs: {int(permits_by_submission_origin['n_submissions_Permittee'].sum()):,} | third-party DMRs: {int(permits_by_submission_origin['n_submissions_Permittee'].sum()):,}')
        only_1p_permits = len(permits_by_submission_origin[permits_by_submission_origin['prop_3p'] == 0])
        f.write(f'Only first-party permits: {only_1p_permits:,} ({only_1p_permits/total_permits * 100:.2f}%)\n')
        mixed_permits = len(permits_by_submission_origin[(permits_by_submission_origin['prop_3p'] > 0 )& (permits_by_submission_origin['prop_3p'] < 1 )])
        f.write(f'Mix of first and third-party permits: {mixed_permits:,} ({mixed_permits/total_permits * 100:.2f}%)\n')
        only_3p_permits = len(permits_by_submission_origin[permits_by_submission_origin['prop_3p'] == 1.0])
        f.write(f'Only third-party permits: {only_3p_permits:,} ({only_3p_permits/total_permits * 100:.2f}%)\n')

    ### Table 1: state-level statistics table
    #format state-level summary stats for table:
    all_states_permit_level_weighted_3p.to_csv(OUT_DIR / 'state_statistics_weighted.csv')
    state_summary_table_for_paper = pd.DataFrame()
    mean_rounding = 2
    std_rounding = 2
    p_rounding = 2
    for i, row in all_states_permit_level_weighted_3p.iterrows():
        #print(state)
        state_summary_table_for_paper.at[i,"Laboratory Certification Required"] = row['certification_required']
        state_summary_table_for_paper.at[i,"State"] = row['state']
        #state_summary_table_for_paper.index.names = ['State']
        state_summary_table_for_paper.at[i, 'Permits'] = int(row['n_permits'])
        state_summary_table_for_paper.at[i, 'First-Party Permits'] = round(row['n_use_1p'], 0)
        state_summary_table_for_paper.at[i, 'Third-Party Permits'] = round(row['n_use_3p'], 0)


        state_summary_table_for_paper.at[i, 'Proportion Using Third Parties'] = round(row['prop_use_3p'],mean_rounding)

        state_summary_table_for_paper.at[i, 'Reported Parameters'] = f"{round(row['mean_non_NA_parameters'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD'] = f"{round(row['sd_non_NA_parameters'],std_rounding)}"
        state_summary_table_for_paper.at[i, 'Reported Parameters (First-Party)'] = f"{round(row['mean_non_NA_parameters_1p'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD (First-Party)'] = f"{round(row['sd_non_NA_parameters_1p'],std_rounding)}"

        state_summary_table_for_paper.at[i, 'Reported Parameters (Third-Party)'] = f"{round(row['mean_non_NA_parameters_3p'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD (Third-Party)'] = f"{round(row['sd_non_NA_parameters_3p'],std_rounding)}"
        state_summary_table_for_paper.at[i, 'Delta Parameters'] = f"{round(row['mean_non_NA_parameters_3p']- row['mean_non_NA_parameters_1p'], mean_rounding)}"
        p_value = scipy.stats.ttest_ind_from_stats(mean1=row['mean_non_NA_parameters_1p'],\
                                                                                        std1=row['sd_non_NA_parameters_1p'],\
                                                                                        nobs1=row['n_use_1p'],\
                                                                                        mean2=row['mean_non_NA_parameters_3p'],\
                                                                                        std2=row['sd_non_NA_parameters_3p'],\
                                                                                        nobs2=row['n_use_3p'],\
                                                                                        equal_var=False,\
                                                                                        )[1]
        state_summary_table_for_paper.at[i, 'p value'] = f"{round(p_value,p_rounding)}"
        list_cols = ['State', 'Permits',"Proportion Using Third Parties",'First-Party Permits', "Reported Parameters (First-Party)",'SD (First-Party)','Third-Party Permits',"Reported Parameters (Third-Party)",'SD (Third-Party)', "Delta Parameters", 'p value']
        state_summary_table_for_paper = state_summary_table_for_paper.replace("nan","")

    state_summary_table_for_paper['Permits'] = state_summary_table_for_paper['Permits'].astype(int)
    state_summary_table_for_paper['First-Party Permits'] = state_summary_table_for_paper['First-Party Permits'].astype(int)
    state_summary_table_for_paper['Third-Party Permits'] = state_summary_table_for_paper['Third-Party Permits'].astype(int)
    state_summary_table_for_paper['Proportion Using Third Parties'] = state_summary_table_for_paper['Proportion Using Third Parties'].astype(str)

    state_summary_table_for_paper[list_cols].sort_values(["Proportion Using Third Parties", "Third-Party Permits"], ascending=False).to_latex(OUT_DIR/"state_summary_table_weighted.tex",index=False)
    
    #format state-level summary stats for table:
    all_states_permit_level_separate.to_csv(OUT_DIR / 'state_statistics_separated.csv')
    
    state_summary_table_for_paper = pd.DataFrame()
    mean_rounding = 2
    std_rounding = 2
    p_rounding = 2
    for i, row in all_states_permit_level_separate.iterrows():
        #print(state)
        state_summary_table_for_paper.at[i,"Laboratory Certification Required"] = row['certification_required']
        state_summary_table_for_paper.at[i,"State"] = row['state']
        #state_summary_table_for_paper.index.names = ['State']
        state_summary_table_for_paper.at[i, 'Permits'] = int(row['n_permits'])
        state_summary_table_for_paper.at[i, 'First-Party Permits'] = round(row['n_use_1p'], 0)
        state_summary_table_for_paper.at[i, 'Third-Party Permits'] = round(row['n_use_3p'], 0)
        state_summary_table_for_paper.at[i, 'Mixed Permits'] = round(row['n_mixed'], 0)

        state_summary_table_for_paper.at[i, 'Proportion Using Third Parties'] = round(row['prop_use_3p'],mean_rounding)

        state_summary_table_for_paper.at[i, 'Reported Parameters'] = f"{round(row['mean_non_NA_parameters'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD Parameters'] = f"{round(row['sd_non_NA_parameters'],std_rounding)}"
        state_summary_table_for_paper.at[i, 'Reported Parameters (First-Party)'] = f"{round(row['mean_non_NA_parameters_1p'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD Parameters (First-Party)'] = f"{round(row['sd_non_NA_parameters_1p'],std_rounding)}"

        state_summary_table_for_paper.at[i, 'Reported Parameters (Third-Party)'] = f"{round(row['mean_non_NA_parameters_3p'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD Parameters (Third-Party)'] = f"{round(row['sd_non_NA_parameters_3p'],std_rounding)}"
        state_summary_table_for_paper.at[i, 'Delta Parameters'] = f"{round(row['mean_non_NA_parameters_3p']- row['mean_non_NA_parameters_1p'], mean_rounding)}"
        p_value = scipy.stats.ttest_ind_from_stats(mean1=row['mean_non_NA_parameters_1p'],\
                                                                                        std1=row['sd_non_NA_parameters_1p'],\
                                                                                        nobs1=row['n_use_1p'],\
                                                                                        mean2=row['mean_non_NA_parameters_3p'],\
                                                                                        std2=row['sd_non_NA_parameters_3p'],\
                                                                                        nobs2=row['n_use_3p'],\
                                                                                        equal_var=False,\
                                                                                        )[1]
        state_summary_table_for_paper.at[i, 'p value parameters'] = f"{round(p_value,p_rounding)}"
        
        state_summary_table_for_paper.at[i, 'Reported Parameters (Mixed)'] = f"{round(row['mean_non_NA_parameters_mixed'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD Parameters (Mixed)'] = f"{round(row['sd_non_NA_parameters_mixed'],std_rounding)}"

        state_summary_table_for_paper.at[i, 'Permit Features'] = f"{round(row['mean_n_features'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD Features'] = f"{round(row['sd_n_features'],std_rounding)}"
        state_summary_table_for_paper.at[i, 'Permit Features (First-Party)'] = f"{round(row['mean_n_features_1p'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD Features (First-Party)'] = f"{round(row['sd_n_features_1p'],std_rounding)}"

        state_summary_table_for_paper.at[i, 'Permit Features (Third-Party)'] = f"{round(row['mean_n_features_3p'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD Features (Third-Party)'] = f"{round(row['sd_n_features_3p'],std_rounding)}"
        state_summary_table_for_paper.at[i, 'Delta Features'] = f"{round(row['mean_n_features_3p']- row['mean_n_features_1p'], mean_rounding)}"
        p_value = scipy.stats.ttest_ind_from_stats(mean1=row['mean_n_features_1p'],\
                                                                                        std1=row['sd_n_features_1p'],\
                                                                                        nobs1=row['n_use_1p'],\
                                                                                        mean2=row['mean_n_features_3p'],\
                                                                                        std2=row['sd_n_features_3p'],\
                                                                                        nobs2=row['n_use_3p'],\
                                                                                        equal_var=False,\
                                                                                        )[1]
        state_summary_table_for_paper.at[i, 'p value features'] = f"{round(p_value,p_rounding)}"
        
        state_summary_table_for_paper.at[i, 'Permit Features (Mixed)'] = f"{round(row['mean_n_features_mixed'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD Features (Mixed)'] = f"{round(row['sd_n_features_mixed'],std_rounding)}"
        
        state_summary_table_for_paper.at[i, 'DMRs Submitted'] = f"{round(row['mean_n_DMRs'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD DMRs'] = f"{round(row['sd_n_DMRs'],std_rounding)}"
        state_summary_table_for_paper.at[i, 'DMRs Submitted (First-Party)'] = f"{round(row['mean_n_DMRs_1p'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD DMRs (First-Party)'] = f"{round(row['sd_n_DMRs_1p'],std_rounding)}"

        state_summary_table_for_paper.at[i, 'DMRs Submitted (Third-Party)'] = f"{round(row['mean_n_DMRs_3p'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD DMRs (Third-Party)'] = f"{round(row['sd_n_DMRs_3p'],std_rounding)}"
        state_summary_table_for_paper.at[i, 'Delta DMRs'] = f"{round(row['mean_n_DMRs_3p']- row['mean_n_DMRs_1p'], mean_rounding)}"
        p_value = scipy.stats.ttest_ind_from_stats(mean1=row['mean_n_DMRs_1p'],\
                                                                                        std1=row['sd_n_DMRs_1p'],\
                                                                                        nobs1=row['n_use_1p'],\
                                                                                        mean2=row['mean_n_DMRs_3p'],\
                                                                                        std2=row['sd_n_DMRs_3p'],\
                                                                                        nobs2=row['n_use_3p'],\
                                                                                        equal_var=False,\
                                                                                        )[1]
        state_summary_table_for_paper.at[i, 'p value DMRs'] = f"{round(p_value,p_rounding)}"
        
        state_summary_table_for_paper.at[i, 'DMRs Submitted (Mixed)'] = f"{round(row['mean_n_DMRs_mixed'],mean_rounding)}"
        state_summary_table_for_paper.at[i, 'SD DMRs (Mixed)'] = f"{round(row['sd_n_DMRs_mixed'],std_rounding)}"

    state_summary_table_for_paper = state_summary_table_for_paper.replace("nan","")
    state_summary_table_for_paper = state_summary_table_for_paper.fillna("")
    state_summary_table_for_paper['Permits'] = state_summary_table_for_paper['Permits'].astype(int)
    state_summary_table_for_paper['First-Party Permits'] = state_summary_table_for_paper['First-Party Permits'].astype(int)
    state_summary_table_for_paper['Third-Party Permits'] = state_summary_table_for_paper['Third-Party Permits'].astype(int)
    state_summary_table_for_paper['Proportion Using Third Parties'] = state_summary_table_for_paper['Proportion Using Third Parties'].astype(str)
    list_cols = ['Laboratory Certification Required','State', 'Permits',"Proportion Using Third Parties",
                    'First-Party Permits',"Permit Features (First-Party)",'SD Features (First-Party)',
                    "DMRs Submitted (First-Party)",'SD Parameters (First-Party)',
                    "Reported Parameters (First-Party)",'SD Parameters (First-Party)',
                    'Third-Party Permits', "Permit Features (Third-Party)",'SD Features (Third-Party)',
                    "DMRs Submitted (Third-Party)",'SD DMRs (Third-Party)',
                    "Reported Parameters (Third-Party)",'SD Parameters (Third-Party)', 
                    #"Delta Features","Delta DMRs", "Delta Parameters", 
                    #'p value features', 'p value DMRs', 'p value parameters',
                    "Mixed Permits", "Permit Features (Mixed)", "SD Features (Mixed)", 
                    "Reported Parameters (Mixed)", "SD Parameters (Mixed)",
                    "DMRs Submitted (Mixed)", "SD DMRs (Mixed)"
                    ]
    state_summary_table_for_paper[list_cols].sort_values(['Laboratory Certification Required', "Third-Party Permits", "Proportion Using Third Parties"], ascending=False).set_index(['Laboratory Certification Required', 'State']).to_latex(OUT_DIR/"state_summary_table_separated.tex", sparsify=True)

    state_order = state_summary_table_for_paper.sort_values(['Laboratory Certification Required', "Third-Party Permits", "Proportion Using Third Parties"], ascending=False)['State']
    state_order = pd.concat([state_order, pd.Series(['Nationwide'])])
    palette = ['#1f77b4', '#2ca02c','#ff7f0e'] #['#ece2f0','#a6bddb','#1c9099']
    
    with open(OUT_DIR/ 'lab_certification_stats.txt', 'w') as f:
        f.write(f"""
Number of states {all_permits['state'].nunique()}, 
Certification required {all_permits[all_permits['certification_required'] == 'Yes']['state'].nunique()}
No certification required {all_permits[all_permits['certification_required'] == 'No']['state'].nunique()}\n
                """)
        f.write(f"""
Number of Permits {all_permits['npdes_permit_id'].nunique()}
Certification required {all_permits[all_permits['certification_required'] == 'Yes']['npdes_permit_id'].nunique()}
No certification required {all_permits[all_permits['certification_required'] == 'No']['npdes_permit_id'].nunique()}\n
                """)
        f.write(f"""
Lab users (weighted) {all_permits['prop_3p'].sum()}
Non lab users (weighted) {(1- all_permits['prop_3p']).sum()}
Lab users (certification) {all_permits[all_permits['certification_required'] == 'Yes']['prop_3p'].sum()}
Non Lab users (certification) {(1-all_permits[all_permits['certification_required'] == 'Yes']['prop_3p']).sum()}

Lab users (No certification) {all_permits[all_permits['certification_required'] == 'No']['prop_3p'].sum()}
Non Lab users (No certification) {(1-all_permits[all_permits['certification_required'] == 'No']['prop_3p']).sum()}\n
                """)
        f.write(f"""
Prop Lab users (weighted) {all_permits['prop_3p'].sum()/len(all_permits)}
Prop Lab users (certification) {all_permits[all_permits['certification_required'] == 'Yes']['prop_3p'].sum()/len(all_permits[all_permits['certification_required'] == 'Yes'])} 
Prop Lab users (No certification) {all_permits[all_permits['certification_required'] == 'No']['prop_3p'].sum()/len(all_permits[all_permits['certification_required'] == 'No'])}\n
                """)
        
    #copy the whole dataframe with the state "nationwide" to calculate and plot total stats
    all_permits_total = all_permits.copy()
    all_permits_total['state'] = 'Nationwide'
    all_permits_total['certification_required'] = 'N/A'
    all_permits_total = pd.concat([all_permits, all_permits_total])
    all_permits_total['state'] = pd.Categorical(all_permits_total['state'], categories=state_order.iloc[::-1], ordered=True)
    all_permits_total['state_code'] = all_permits_total['state'].cat.codes
    state_labels = dict(enumerate(all_permits_total['state'].cat.categories)) #create mapping to and from numeric state codes
    all_permits_total = all_permits_total.drop(columns=['State']).rename(columns={'n_features':'Permit Features',
                        'n_DMRs': 'DMRs Submitted',
                        'n_value_parameters': 'Parameters per DMR',
                        'submission_source': 'Submission Source',
                        'prop_3p': 'Proportion Submitted by Third-party',
                        'state': 'State'
                        })
    # Mapping from facet values to custom l abels
    name_map = {
        'Yes': 'Lab Certification Required',
        'No': 'Certification Not Required',
        'N/A': ''
    }
    patterns = ['/', '.', '|']
    fig, ax = plt.subplots(figsize = (10, 10))
    sns.histplot(
            data = all_permits_total[all_permits_total['State']!= 'Nationwide'],
            y = 'state_code',
            hue='Submission Source',
            hue_order = ['First-party', 'Mixed', 'Third-party'],
            palette=palette,
            stat= 'count',
            multiple = 'stack',
            discrete=True,
            ax = ax)
    for i, container in enumerate(reversed(ax.containers)):
        # Apply pattern to each group of bars
        for bar in container:
            bar.set_hatch(patterns[i])
            bar.set_edgecolor('black')
            bar.set_linewidth(0.5)
    for i, patch in enumerate(ax.legend_.get_patches()):
        patch.set_hatch(patterns[i])
        patch.set_edgecolor('black')
        patch.set_linewidth(0.5)
    fig.tight_layout()
    ax.set_xlabel('Number of Permits')
    ax.set_ylabel('State')
    # Get the state codes and labels
    codes = all_permits_total[all_permits_total['State']!= 'Nationwide']['state_code']
    # Set the ticks and labels in one step using seaborn's style-aware method
    ax.set_yticks(codes)
    ax.set_yticklabels([state_labels[code] for code in codes],
           fontfamily = plt.rcParams['font.sans-serif'][0],
           fontsize = plt.rcParams['font.size'])
    plt.savefig(OUT_DIR/ 'state_n_permits_barplot.png')
    plt.savefig(OUT_DIR/ 'state_n_permits_barplot.pdf')

    fig, ax = plt.subplots(figsize = (10, 10))
    sns.histplot(data=all_permits_total[all_permits_total['State']!= 'Nationwide'],
                y='state_code', 
                hue='Submission Source', 
                hue_order = ['First-party', 'Mixed', 'Third-party'],
                palette = palette,
                stat= 'percent',
                multiple = 'fill',
                common_norm = False,
                discrete=True,
                ax = ax)
    # Apply patterns to bars
    for i, container in enumerate(reversed(ax.containers)):
        # Apply pattern to each group of bars
        for bar in container:
            bar.set_hatch(patterns[i])
            bar.set_edgecolor('black')
            bar.set_linewidth(0.5)
    # for i, patch in enumerate(ax.legend_.get_patches()):
    #     patch.set_hatch(patterns[i])
    #     patch.set_edgecolor('black')
    #     patch.set_linewidth(0.5)
    fig.tight_layout()
    ax.set_xlabel('Percent of Permits')
    ax.set_ylabel('State')
    # Get the state codes and labels
    codes = all_permits_total[all_permits_total['State']!= 'Nationwide']['state_code']
    # Set the ticks and labels in one step using seaborn's style-aware method
    ax.set_yticks(codes)
    ax.set_yticklabels([state_labels[code] for code in codes],
           fontfamily = plt.rcParams['font.sans-serif'][0],
           fontsize = plt.rcParams['font.size'])
    ax.get_legend().remove()
    plt.savefig(OUT_DIR/ 'state_pct_source_barplot.png')
    plt.savefig(OUT_DIR/ 'state_pct_source_barplot.pdf')

    ## Number of parameters submitted per permit (no mixed permits):
    g = sns.catplot(all_permits_total,
                    x='Parameters per DMR',
                    y = 'State',
                    errorbar= 'se',
                    linestyle = 'none',
                    markersize=5,
                    err_kws={'linewidth':3},
                    order = state_order,
                    hue = 'Submission Source',
                    hue_order = ['First-party', 'Mixed', 'Third-party'],
                    markers = ['o', 's', 'D'],     # Define markers for each hue group
                    palette=palette,
                    kind='point',
                    aspect=0.4,
                    height = 12)
    g.figure.tight_layout()
    x_range = [5, 25]
    group_stats = all_permits_total.groupby(["State", "Submission Source"])["Parameters per DMR"].agg(["mean", "count", "std"])
    group_stats["se"] = group_stats["std"] / np.sqrt(group_stats["count"])
    for ax in g.axes.flat:
        # Truncate the y-axis
        ax.set_xlim(x_range)
        # Overlay new markers if mean outside x_range
        facet_value = ax.get_title().split(' = ')[-1] 
        sub_order = state_order[state_order.isin(all_permits_total[all_permits_total['certification_required'] == facet_value]['State'].unique())]
        for i, state in enumerate(sub_order):
            for j, source in enumerate(['First-party', 'Mixed', 'Third-party']):
                idx = (state, source)
                if idx in group_stats.index:
                    if group_stats.loc[(state, source)]["mean"] > x_range[1]:
                        ax.scatter(x_range[1]-.1, i, marker='>', color=palette[j], zorder=5, s=50)
                    elif group_stats.loc[(state, source)]["mean"] < x_range[0]:
                        ax.scatter(x_range[0]+.1, i, marker='<', color=palette[j], zorder=5, s=50)

    g.figure.savefig(OUT_DIR/ 'state_n_parameters_point_plot.png')
    g.figure.savefig(OUT_DIR/ 'state_n_parameters_point_plot.pdf')

    ## Number of parameters submitted per permit (no mixed permits):
    all_permits_total_no_mixed = all_permits_total[all_permits_total['Submission Source'] != 'Mixed'] 
    g = sns.catplot(all_permits_total_no_mixed,
                    x='Parameters per DMR',
                    y = 'State',
                    errorbar= 'se',
                    linestyle = 'none',
                    markersize=5,
                    err_kws={'linewidth':3},
                    order = state_order,
                      hue = 'Submission Source',
                      hue_order = ['First-party', 'Third-party'],
                    markers = ['o', 'D'],     # Define markers for each hue group
                      palette= palette[0:3:2],
                      kind='point',
                      aspect=0.4,
                      height = 12)
    g.figure.tight_layout()
    x_range = [5, 25]
    group_stats = all_permits_total_no_mixed.groupby(["State", "Submission Source"])["Parameters per DMR"].agg(["mean", "count", "std"])
    group_stats["se"] = group_stats["std"] / np.sqrt(group_stats["count"])

    for ax in g.axes.flat:
        # Truncate the y-axis
        ax.set_xlim(x_range)
        # Overlay new markers if mean outside x_range
        facet_value = ax.get_title().split(' = ')[-1] 
        sub_order = state_order[state_order.isin(all_permits_total_no_mixed[all_permits_total_no_mixed['certification_required'] == facet_value]['State'].unique())]
        for i, state in enumerate(sub_order):
            for j, source in enumerate(['First-party', 'Third-party']):
                idx = (state, source)
                if idx in group_stats.index:
                    if group_stats.loc[(state, source)]["mean"] > x_range[1]:
                        ax.scatter(x_range[1]-.1, i, marker='>', color=palette[j], zorder=5, s=50)
                    elif group_stats.loc[(state, source)]["mean"] < x_range[0]:
                        ax.scatter(x_range[0]+.1, i, marker='<', color=palette[j], zorder=5, s=50)

    g.figure.tight_layout()
    g.figure.savefig(OUT_DIR/ 'state_n_parameters_point_plot_no_mixed.png')
    g.figure.savefig(OUT_DIR/ 'state_n_parameters_point_plot_no_mixed.pdf')

    ## Number of DMRs per permit:
    g = sns.catplot(all_permits_total,
                    x='DMRs Submitted',
                    y = 'State',
                        errorbar= 'se',
                        linestyle = 'none',
                        markersize=5,
                        err_kws={'linewidth':3},
                        order = state_order,
                      hue = 'Submission Source',
                      hue_order = ['First-party', 'Mixed', 'Third-party'],
                    markers = ['o', 's', 'D'],     # Define markers for each hue group
                      kind='point',
                      aspect=0.4,
                      height = 12)
    g.figure.tight_layout()
    g.figure.savefig(OUT_DIR/ 'state_n_dmrs_point_plot.png')
    g.figure.savefig(OUT_DIR/ 'state_n_dmrs_point_plot.pdf')
    
    ## Proprotion of third-party submissions per permit:
    g = sns.catplot(all_permits_total,
                    x='Proportion Submitted by Third-party',
                    y = 'State',
                    errorbar= 'se',
                    linestyle = 'none',
                    markersize=5,
                    err_kws={'linewidth':3},
                    order = state_order,
                      hue = 'Submission Source',
                      hue_order = ['First-party', 'Mixed', 'Third-party'],
                    markers = ['o', 's', 'D'],     # Define markers for each hue group
                      kind='point',
                      aspect=0.66,
                      height = 12)
    g.figure.tight_layout()

    g.figure.savefig(OUT_DIR/ 'state_prop_3p_point_plot.png')
    g.figure.savefig(OUT_DIR/ 'state_prop_3p_point_plot.pdf')

    ## Number of features per permit:
    g = sns.catplot(all_permits_total,
                    x='Permit Features',
                    y = 'State',
                    errorbar= 'se',
                    linestyle = 'none',
                    markersize=5,
                    err_kws={'linewidth':3},
                    order = state_order,
                      hue = 'Submission Source',
                      hue_order = ['First-party', 'Mixed', 'Third-party'],
                    markers = ['o', 's', 'D'],     # Define markers for each hue group
                      kind='point',
                      aspect=0.4,
                      height = 12)
    g.figure.tight_layout()
    x_range = [.25, 5]
    # Get point estimates (means) manually
    group_stats = all_permits_total.groupby(["State", "Submission Source"])["Permit Features"].agg(["mean", "count", "std"])
    group_stats["se"] = group_stats["std"] / np.sqrt(group_stats["count"])
    for ax in g.axes.flat:
        # Truncate the y-axis
        ax.set_xlim(x_range)
        # Overlay new markers if mean outside x_range
        facet_value = ax.get_title().split(' = ')[-1] 
        sub_order = state_order[state_order.isin(all_permits_total[all_permits_total['certification_required'] == facet_value]['State'].unique())]
        for i, state in enumerate(sub_order):
            for j, source in enumerate(['First-party', 'Mixed', 'Third-party']):
                idx = (state, source)
                if idx in group_stats.index:
                    if group_stats.loc[(state, source)]["mean"] > x_range[1]:
                        ax.scatter(x_range[1]-.1, i, marker='>', color=palette[j], zorder=5, s=50)
                    elif group_stats.loc[(state, source)]["mean"] < x_range[0]:
                        ax.scatter(x_range[0]+.1, i, marker='<', color=palette[j], zorder=5, s=50)

    g.figure.savefig(OUT_DIR/ 'state_n_features_point_plot.png')
    g.figure.savefig(OUT_DIR/ 'state_n_features_point_plot.pdf')

    #combine the ones of the above that we want to put in the paper into one graph:
    all_permits_total_long = all_permits_total.melt(id_vars=['State','Submission Source'], 
                                                    value_vars=['Permit Features', 
                                                                'DMRs Submitted',
                                                                'Parameters per DMR'],
                                                    var_name="metric",
                                                    value_name='value')
    xlims = {
    "Permit Features": (0, 5),
    "DMRs Submitted": (1, 100),
    "Parameters per DMR": (0,25)
    }
    g = sns.catplot(
        all_permits_total_long,
        x="value", y="State",
        col="metric",     # Creates 3 panels: Permit Features, DMRs Submitted, Parameters per DMR
        kind="point",
        sharey=True,      # Share y-axis categories
        sharex=False,
        aspect=0.6,
        height = 12,
        errorbar= 'se',
        linestyle = 'none',
        markersize=7,
        err_kws={'linewidth':2},
        order = state_order,
        hue = 'Submission Source',
        hue_order = ['First-party', 'Mixed', 'Third-party'],
        markers = ['o', 's', 'D'],     # Define markers for each hue group
        palette=palette
    )   
    g.set_titles("")
    for ax, label in zip(g.axes.flat, g.col_names):
        x_range = xlims[label]
        ax.set_xlabel(label)
        ax.set_xlim(x_range)
        # Overlay new markers if mean outside x_range
        group_stats = all_permits_total.groupby(["State", "Submission Source"])[label].agg(["mean", "count", "std"])
        group_stats["se"] = group_stats["std"] / np.sqrt(group_stats["count"])
        for i, state in enumerate(state_order):
            for j, source in enumerate(['First-party', 'Mixed', 'Third-party']):
                idx = (state, source)
                if idx in group_stats.index:
                    if group_stats.loc[(state, source)]["mean"] > x_range[1]:
                        ax.scatter(x_range[1]-.1, i, marker='>', color=palette[j], zorder=5, s=50)
                    elif group_stats.loc[(state, source)]["mean"] < x_range[0]:
                        ax.scatter(x_range[0]+.1, i, marker='<', color=palette[j], zorder=5, s=50)

    g.figure.savefig(OUT_DIR/ 'final_state_stat_plot.png')
    g.figure.savefig(OUT_DIR/ 'final_state_stat_plot.pdf')

    def facet_histplot(data, **kwargs):
        #this function lets`` us use our state names as categorical variables in the histplot, 
        # relabeling the ticks as the state names
        ax = plt.gca()
        sns.histplot(
            data = data,
            y = 'state_code',
            hue='Submission Source',
            hue_order = ['First-party', 'Mixed', 'Third-party'],
            palette = palette,
            stat= 'count',
            multiple = 'stack',
            discrete=True,
            **kwargs
        )
        codes_in_facet = sorted(data['state_code'].unique())
        # Set ticks and labels in one step using seaborn's style-aware method
        ax.set(yticks=codes_in_facet, yticklabels=[state_labels[code] for code in codes_in_facet])
        # Flip axis so lowest code appears at top (the desired order)
        ax.invert_yaxis()
    def catplot_ordered(data,  x = None, **kwargs):
        state_order = data['State'].cat.categories
        state_order = state_order[state_order.isin(data['State'].unique())]
        sns.pointplot(data=data,
                x = x,
                y = 'State',
                order = state_order,
                **kwargs
        )
    g = sns.FacetGrid(all_permits_total, row='certification_required',
                      #we omit this because it causes a bug with the histplot for some reason
                      #hue = 'Submission Source', palette = palette,
                        #hue_order = ['First-party', 'Mixed', 'Third-party'],
                       sharey=False, sharex= False,
                       row_order = ['Yes', 'No', 'N/A'],
                       height=4, aspect = 2,
                       gridspec_kws={'height_ratios':[12, 16, 1]})

    g.map_dataframe(facet_histplot)
    g.figure.set_size_inches(10, 18)
    g.set_axis_labels("Number of Permits", "State")
    #manually create the legend 
    from matplotlib.patches import Patch
    handles = [
    Patch(color=palette[0], label='First-party'),
    Patch(color=palette[1], label='Mixed'),
    Patch(color=palette[2], label='Third-party')
    ]
    #add custom legend
    g.figure.legend(handles=handles, title='Submission Source', loc='center right')

    #Set custom titles
    for ax in g.axes.flat:
        facet_value = ax.get_title().split(' = ')[-1]  # Extract current facet value
        if facet_value in name_map:
            ax.set_title(name_map[facet_value])
        if facet_value != 'N/A':
            ax.set_xlim(0, 4000)
    g.figure.savefig(OUT_DIR/ 'state_n_permits_barplot_by_cert_req.png')
    g.figure.savefig(OUT_DIR/ 'state_n_permits_barplot_by_cert_req.pdf')

    
    ## Number of parameters submitted per permit (no mixed permits):
    g = sns.FacetGrid(all_permits_total, row='certification_required', 
                      hue = 'Submission Source', sharey=False,
                      hue_order = ['First-party', 'Mixed', 'Third-party'],
                      row_order = ['Yes', 'No', 'N/A'],
                       height=4, aspect= 2,
                       gridspec_kws={'height_ratios':[12, 16, 1]})
    g.map_dataframe(catplot_ordered,  x='Parameters per DMR',
                        errorbar= 'se',
                        linestyle = 'none',
                        markersize=5,
                        err_kws={'linewidth':3})
    g.figure.tight_layout()
    x_range = [5, 25]
    group_stats = all_permits_total.groupby(["State", "Submission Source"])["Parameters per DMR"].agg(["mean", "count", "std"])
    group_stats["se"] = group_stats["std"] / np.sqrt(group_stats["count"])

    for ax in g.axes.flat:
        # Truncate the y-axis
        ax.set_xlim(x_range)
        # Overlay new markers if mean outside x_range
        facet_value = ax.get_title().split(' = ')[-1] 
        sub_order = state_order[state_order.isin(all_permits_total[all_permits_total['certification_required'] == facet_value]['State'].unique())]
        for i, state in enumerate(sub_order):
            for j, source in enumerate(['First-party', 'Mixed', 'Third-party']):
                idx = (state, source)
                if idx in group_stats.index:
                    if group_stats.loc[(state, source)]["mean"] > x_range[1]:
                        ax.scatter(x_range[1]-.1, i, marker='>', color=palette[j], zorder=5, s=50)
                    elif group_stats.loc[(state, source)]["mean"] < x_range[0]:
                        ax.scatter(x_range[0]+.1, i, marker='<', color=palette[j], zorder=5, s=50)
    g.figure.set_size_inches(8, 18)
    #Set custom titles
    for ax in g.axes.flat:
        facet_value = ax.get_title().split(' = ')[-1]  # Extract current facet value
        if facet_value in name_map:
            ax.set_title(name_map[facet_value])
    g.figure.savefig(OUT_DIR/ 'state_n_parameters_point_plot_by_cert_req.png')
    g.figure.savefig(OUT_DIR/ 'state_n_parameters_point_plot_by_cert_req.pdf')

    ## Number of parameters submitted per permit (no mixed permits):
    all_permits_total_no_mixed = all_permits_total[all_permits_total['Submission Source'] != 'Mixed'] 
    g = sns.FacetGrid(all_permits_total_no_mixed, row='certification_required', 
                      hue = 'Submission Source', palette = palette, sharey=False,
                      hue_order = ['First-party', 'Mixed', 'Third-party'],
                       row_order = ['Yes', 'No', 'N/A'],
                       height=4, aspect = 2,
                       gridspec_kws={'height_ratios':[12, 16, 1]})
    g.map_dataframe(catplot_ordered, x='Parameters per DMR',
                        errorbar= 'se',
                        linestyle = 'none',
                        markersize=5,
                        err_kws={'linewidth':3})
    g.figure.tight_layout()
    x_range = [5, 25]
    group_stats = all_permits_total.groupby(["State", "Submission Source"])["Parameters per DMR"].agg(["mean", "count", "std"])
    group_stats["se"] = group_stats["std"] / np.sqrt(group_stats["count"])

    for ax in g.axes.flat:
        # Truncate the y-axis
        ax.set_xlim(x_range)
        # Overlay new markers if mean outside x_range
        facet_value = ax.get_title().split(' = ')[-1] 
        sub_order = state_order[state_order.isin(all_permits_total[all_permits_total['certification_required'] == facet_value]['State'].unique())]
        for i, state in enumerate(sub_order):
            for j, source in enumerate(['First-party', 'Third-party']):
                idx = (state, source)
                if idx in group_stats.index:
                    if group_stats.loc[(state, source)]["mean"] > x_range[1]:
                        ax.scatter(x_range[1]-.1, i, marker='>', color=palette[j], zorder=5, s=50)
                    elif group_stats.loc[(state, source)]["mean"] < x_range[0]:
                        ax.scatter(x_range[0]+.1, i, marker='<', color=palette[j], zorder=5, s=50)
    g.figure.set_size_inches(8, 18)
    #Set custom titles
    for ax in g.axes.flat:
        facet_value = ax.get_title().split(' = ')[-1]  # Extract current facet value
        if facet_value in name_map:
            ax.set_title(name_map[facet_value])
    g.figure.savefig(OUT_DIR/ 'state_n_parameters_point_plot_no_mixed_by_cert_req.png')
    g.figure.savefig(OUT_DIR/ 'state_n_parameters_point_plot_no_mixed_by_cert_req.pdf')

    ## Number of DMRs per permit:
    g = sns.FacetGrid(all_permits_total, row='certification_required', 
                      hue = 'Submission Source', palette = palette, sharey=False,
                       row_order = ['Yes', 'No', 'N/A'],
                      hue_order = ['First-party', 'Mixed', 'Third-party'],
                       height=4, aspect = 2,
                       gridspec_kws={'height_ratios':[12, 16, 1]})
    g.map_dataframe(catplot_ordered, x='DMRs Submitted',
                        errorbar= 'se',
                        linestyle = 'none',
                        markersize=5,
                        err_kws={'linewidth':3})
    g.figure.tight_layout()
    g.figure.set_size_inches(8, 18)
    #Set custom titles
    for ax in g.axes.flat:
        facet_value = ax.get_title().split(' = ')[-1]  # Extract current facet value
        if facet_value in name_map:
            ax.set_title(name_map[facet_value])
    g.figure.savefig(OUT_DIR/ 'state_n_dmrs_point_plot_by_cert_req.png')
    g.figure.savefig(OUT_DIR/ 'state_n_dmrs_point_plot_by_cert_req.pdf')
    
    ## Proprotion of third-party submissions per permit:
    g = sns.FacetGrid(all_permits_total, row='certification_required', sharey=False,
                      hue = 'Submission Source', palette = palette,
                       row_order = ['Yes', 'No', 'N/A'],
                      hue_order = ['First-party', 'Mixed', 'Third-party'],
                       height=4, aspect = 2,
                       gridspec_kws={'height_ratios':[12, 16, 1]})
    g.map_dataframe(catplot_ordered, x='Proportion Submitted by Third-party',
                        errorbar= 'se',
                        linestyle = 'none',
                        markersize=5,
                        err_kws={'linewidth':3})
    g.figure.tight_layout()
    g.figure.set_size_inches(8, 18)
    #Set custom titles
    for ax in g.axes.flat:
        facet_value = ax.get_title().split(' = ')[-1]  # Extract current facet value
        if facet_value in name_map:
            ax.set_title(name_map[facet_value])
    g.figure.savefig(OUT_DIR/ 'state_prop_3p_point_plot_by_cert_req.png')
    g.figure.savefig(OUT_DIR/ 'state_prop_3p_point_plot_by_cert_req.pdf')

    ## Number of features per permit:
    g = sns.FacetGrid(all_permits_total, row='certification_required', 
                      hue = 'Submission Source', sharey=False,
                      palette = palette, row_order = ['Yes', 'No', 'N/A'],
                      hue_order = ['First-party', 'Mixed', 'Third-party'],
                       height=4, aspect = 2,
                       gridspec_kws={'height_ratios':[12, 16, 1]})
    g.map_dataframe(catplot_ordered, x = 'Permit Features',
                errorbar= 'se',
                linestyle = 'none',
                markersize=5,
                err_kws={'linewidth':3}
    )
    x_range = [.25, 5]
    # Get point estimates (means) manually
    group_stats = all_permits_total.groupby(["State", "Submission Source"])["Permit Features"].agg(["mean", "count", "std"])
    group_stats["se"] = group_stats["std"] / np.sqrt(group_stats["count"])
    for ax in g.axes.flat:
        # Truncate the y-axis
        ax.set_xlim(x_range)
        # Overlay new markers if mean outside x_range
        facet_value = ax.get_title().split(' = ')[-1] 
        sub_order = state_order[state_order.isin(all_permits_total[all_permits_total['certification_required'] == facet_value]['State'].unique())]
        for i, state in enumerate(sub_order):
            for j, source in enumerate(['First-party', 'Mixed', 'Third-party']):
                idx = (state, source)
                if idx in group_stats.index:
                    if group_stats.loc[(state, source)]["mean"] > x_range[1]:
                        ax.scatter(x_range[1]-.1, i, marker='>', color=palette[j], zorder=5, s=50)
                    elif group_stats.loc[(state, source)]["mean"] < x_range[0]:
                        ax.scatter(x_range[0]+.1, i, marker='<', color=palette[j], zorder=5, s=50)

    g.figure.set_size_inches(8, 18)
    #Set custom titles
    for ax in g.axes.flat:
        facet_value = ax.get_title().split(' = ')[-1]  # Extract current facet value
        if facet_value in name_map:
            ax.set_title(name_map[facet_value])
    g.figure.savefig(OUT_DIR/ 'state_n_features_point_plot_by_cert_req.png')
    g.figure.savefig(OUT_DIR/ 'state_n_features_point_plot_by_cert_req.pdf')

    ###Table 2 Balance table for permit characteristics
    icis_permits_latest_versions = icis_permits[icis_permits['latest_version_flag'] == True]
    #one industry category per permit
    sic_categories_all = sic_codes.sort_values(['npdes_permit_id', 'primary_indicator_flag'], ascending=False).groupby('npdes_permit_id').first().reset_index()[['npdes_permit_id', 'sic_category']]
    other_categories = ["Agriculture, Forestry, and Fishing",
                     "Transportation and Communications", 
                     "Utilities (Other)",
                     "Trade, Retail, Finance, Insurance, and Real Estate",
                     "Public Administration",
                     "Construction",
                     "Multiple"]
    sic_categories_all['sic_category'] = [x if not x in other_categories else 'Other Industry' for x in sic_categories_all['sic_category'] ]
    all_permits = all_permits.merge(icis_permits_latest_versions, how='left', left_on='npdes_permit_id', right_on='npdes_permit_id')#.drop('npdes_permit_id', axis='columns')
    all_permits = all_permits.merge(sic_categories_all, how='left', left_on='npdes_permit_id', right_on='npdes_permit_id')#.drop('npdes_permit_id', axis='columns')
    group_comparison_table_weighted = pd.DataFrame()    
    mean_rounding = 2
    std_rounding = 2
    p_rounding = 5
    group_comparison_table_weighted.loc['N', 'First-Party Permits'] = (1-all_permits['prop_3p']).sum().round(0)
    group_comparison_table_weighted.loc['N', 'Third-Party Permits'] = (all_permits['prop_3p']).sum().round(0)

    # documentation for weighted descriptive stats: https://www.statsmodels.org/dev/generated/statsmodels.stats.weightstats.DescrStatsW.html
    group_comparison_table_weighted.loc['Features', 'First-Party Permits'] = ws.DescrStatsW(all_permits['n_features'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Features', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['n_features'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Features (SD)', 'First-Party Permits'] = ws.DescrStatsW(all_permits['n_features'], weights=(1-all_permits['prop_3p'])).std.round(std_rounding)
    group_comparison_table_weighted.loc['Features (SD)', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['n_features'], weights=all_permits['prop_3p']).std.round(std_rounding)
    group_comparison_table_weighted.loc['Features (SD)', :] = group_comparison_table_weighted.loc['Features (SD)', :].map(lambda x: '('+str(x)+')')

    group_comparison_table_weighted.loc['Monitoring Locations', 'First-Party Permits'] = ws.DescrStatsW(all_permits['n_locations'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Monitoring Locations', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['n_locations'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Monitoring Locations (SD)', 'First-Party Permits'] = ws.DescrStatsW(all_permits['n_locations'], weights=(1-all_permits['prop_3p'])).std.round(std_rounding)
    group_comparison_table_weighted.loc['Monitoring Locations (SD)', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['n_locations'], weights=all_permits['prop_3p']).std.round(std_rounding)
    group_comparison_table_weighted.loc['Monitoring Locations (SD)', :] = group_comparison_table_weighted.loc['Monitoring Locations (SD)', :].map(lambda x: '('+str(x)+')')

    group_comparison_table_weighted.loc['Parameters', 'First-Party Permits'] = ws.DescrStatsW(all_permits['n_value_parameters'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Parameters', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['n_value_parameters'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Parameters (SD)', 'First-Party Permits'] = ws.DescrStatsW(all_permits['n_value_parameters'], weights=(1-all_permits['prop_3p'])).std.round(std_rounding)
    group_comparison_table_weighted.loc['Parameters (SD)', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['n_value_parameters'], weights=all_permits['prop_3p']).std.round(std_rounding)
    group_comparison_table_weighted.loc['Parameters (SD)', :] = group_comparison_table_weighted.loc['Parameters (SD)', :].map(lambda x: '('+str(x)+')')

    group_comparison_table_weighted.loc['DMRs Submitted per Permit', 'First-Party Permits'] = ws.DescrStatsW(all_permits['n_DMRs'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['DMRs Submitted per Permit', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['n_DMRs'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['DMRs Submitted per Permit (SD)', 'First-Party Permits'] = ws.DescrStatsW(all_permits['n_DMRs'], weights=(1-all_permits['prop_3p'])).std.round(std_rounding)
    group_comparison_table_weighted.loc['DMRs Submitted per Permit (SD)', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['n_DMRs'], weights=all_permits['prop_3p']).std.round(std_rounding)
    group_comparison_table_weighted.loc['DMRs Submitted per Permit (SD)', :] = group_comparison_table_weighted.loc['DMRs Submitted per Permit (SD)', :].map(lambda x: '('+str(x)+')')

    # individual vs. general
    group_comparison_table_weighted.loc['Individual', 'First-Party Permits'] = ws.DescrStatsW(all_permits['individual_permit_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Individual', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['individual_permit_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['General', 'First-Party Permits'] = ws.DescrStatsW(all_permits['general_permit_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['General', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['general_permit_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    all_permits['Individual/General - Neither'] = np.where((all_permits['individual_permit_flag'] == 0) & (all_permits['general_permit_flag'] == 0), 1, 0)
    group_comparison_table_weighted.loc['Individual/General - Neither', 'First-Party Permits'] = ws.DescrStatsW(all_permits['Individual/General - Neither'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Individual/General - Neither', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['Individual/General - Neither'], weights=all_permits['prop_3p']).mean.round(mean_rounding)

    # wastewater vs. stormwater(though not mutually exclusive?)
    group_comparison_table_weighted.loc['Wastewater', 'First-Party Permits'] = ws.DescrStatsW(all_permits['wastewater_permit_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Wastewater', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['wastewater_permit_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Stormwater', 'First-Party Permits'] = ws.DescrStatsW(all_permits['stormwater_permit_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Stormwater', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['stormwater_permit_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    all_permits['Wastewater/Stormwater - Neither'] = np.where((all_permits['wastewater_permit_flag'] == 0) & (all_permits['stormwater_permit_flag'] == 0), 1, 0)
    group_comparison_table_weighted.loc['Wastewater/Stormwater - Neither', 'First-Party Permits'] = ws.DescrStatsW(all_permits['Wastewater/Stormwater - Neither'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Wastewater/Stormwater - Neither', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['Wastewater/Stormwater - Neither'], weights=all_permits['prop_3p']).mean.round(mean_rounding)

    # sewage permit
    group_comparison_table_weighted.loc['Sewage', 'First-Party Permits'] = ws.DescrStatsW(all_permits['sewage_permit_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Sewage', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['sewage_permit_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    all_permits['Sewage - Missing'] = np.where(pd.isna(all_permits['sewage_permit_flag']), 1, 0)
    group_comparison_table_weighted.loc['Sewage - Missing', 'First-Party Permits'] = ws.DescrStatsW(all_permits['Sewage - Missing'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Sewage - Missing', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['Sewage - Missing'], weights=all_permits['prop_3p']).mean.round(mean_rounding)

    # POTW vs. non-POTW vs. federal (though not sure about reliability of this field?)
    all_permits['potw_flag'] = np.where(all_permits['facility_type_indicator'] == 'POTW', 1, 0)
    group_comparison_table_weighted.loc['POTW', 'First-Party Permits'] = ws.DescrStatsW(all_permits['potw_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['POTW', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['potw_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    all_permits['non_potw_flag'] = np.where(all_permits['facility_type_indicator'] == 'NON-POTW', 1, 0)
    group_comparison_table_weighted.loc['Non-POTW', 'First-Party Permits'] = ws.DescrStatsW(all_permits['non_potw_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Non-POTW', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['non_potw_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    all_permits['federal_flag'] = np.where(all_permits['facility_type_indicator'] == 'FEDERAL', 1, 0)
    group_comparison_table_weighted.loc['Federal', 'First-Party Permits'] = ws.DescrStatsW(all_permits['federal_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Federal', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['federal_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    all_permits['POTW/Non-POTW/Federal - Missing'] = np.where(pd.isna(all_permits['facility_type_indicator']), 1, 0)
    group_comparison_table_weighted.loc['POTW/Non-POTW/Federal - Missing', 'First-Party Permits'] = ws.DescrStatsW(all_permits['POTW/Non-POTW/Federal - Missing'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['POTW/Non-POTW/Federal - Missing', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['POTW/Non-POTW/Federal - Missing'], weights=all_permits['prop_3p']).mean.round(mean_rounding)

    # major vs. minor
    group_comparison_table_weighted.loc['Major', 'First-Party Permits'] = ws.DescrStatsW(all_permits['major_permit_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Major', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['major_permit_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    all_permits['minor_permit_flag'] = np.where(all_permits['major_permit_flag'] == 1, 0, 1)
    group_comparison_table_weighted.loc['Minor', 'First-Party Permits'] = ws.DescrStatsW(all_permits['minor_permit_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Minor', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['minor_permit_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    all_permits['Major/Minor - Missing'] = np.where(pd.isna(all_permits['major_permit_flag']), 1, 0)
    group_comparison_table_weighted.loc['Major/Minor - Missing', 'First-Party Permits'] = ws.DescrStatsW(all_permits['Major/Minor - Missing'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Major/Minor - Missing', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['Major/Minor - Missing'], weights=all_permits['prop_3p']).mean.round(mean_rounding)

    # reporting frequency
    all_permits['monthly_flag'] = np.where(all_permits['reporting_frequency'] == 1, 1, 0)
    all_permits['quarterly_flag'] = np.where(all_permits['reporting_frequency'] == 3, 1, 0)
    all_permits['semiannually_flag'] = np.where(all_permits['reporting_frequency'] == 6, 1, 0)
    all_permits['annually_flag'] = np.where(all_permits['reporting_frequency'] == 12, 1, 0)
    all_permits['other_freq_flag'] = np.where((all_permits['reporting_frequency'] != 1) &
                                                (all_permits['reporting_frequency'] != 3) &
                                                (all_permits['reporting_frequency'] != 6) &
                                                (all_permits['reporting_frequency'] != 12), 1, 0)
    group_comparison_table_weighted.loc['Monthly', 'First-Party Permits'] = ws.DescrStatsW(all_permits['monthly_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Monthly', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['monthly_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Quarterly', 'First-Party Permits'] = ws.DescrStatsW(all_permits['quarterly_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Quarterly', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['quarterly_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Semi-Annually', 'First-Party Permits'] = ws.DescrStatsW(all_permits['semiannually_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Semi-Annually', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['semiannually_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Annually', 'First-Party Permits'] = ws.DescrStatsW(all_permits['annually_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Annually', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['annually_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Other Frequency', 'First-Party Permits'] = ws.DescrStatsW(all_permits['other_freq_flag'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Other Frequency', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['other_freq_flag'], weights=all_permits['prop_3p']).mean.round(mean_rounding)

    # SIC code category
    all_permits['Mining'] = np.where(all_permits['sic_category'] == 'Mining', 1, 0)
    group_comparison_table_weighted.loc['Mining', 'First-Party Permits'] = ws.DescrStatsW(all_permits['Mining'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Mining', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['Mining'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    all_permits['Manufacturing'] = np.where(all_permits['sic_category'] == 'Manufacturing', 1, 0)
    group_comparison_table_weighted.loc['Manufacturing', 'First-Party Permits'] = ws.DescrStatsW(all_permits['Manufacturing'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Manufacturing', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['Manufacturing'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    all_permits['Utilities (Wastewater, Sewage, and Water Supply)'] = np.where(all_permits['sic_category'] == 'Utilities (Wastewater, Sewage, and Water Supply)', 1, 0)
    group_comparison_table_weighted.loc['Utilities (Wastewater, Sewage, and Water Supply)', 'First-Party Permits'] = ws.DescrStatsW(all_permits['Utilities (Wastewater, Sewage, and Water Supply)'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Utilities (Wastewater, Sewage, and Water Supply)', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['Utilities (Wastewater, Sewage, and Water Supply)'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    all_permits['Services'] = np.where(all_permits['sic_category'] == 'Services', 1, 0)
    group_comparison_table_weighted.loc['Services', 'First-Party Permits'] = ws.DescrStatsW(all_permits['Services'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Services', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['Services'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    all_permits['Other Industry'] = np.where(all_permits['sic_category'] == 'Other Industry', 1, 0)
    group_comparison_table_weighted.loc['Other Industry', 'First-Party Permits'] = ws.DescrStatsW(all_permits['Other Industry'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Other Industry', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['Other Industry'], weights=all_permits['prop_3p']).mean.round(mean_rounding)
    all_permits['Missing/Nonclassifiable'] = np.where((all_permits['sic_category'] == 'Nonclassifiable') | (pd.isna(all_permits['sic_category'])), 1, 0)
    group_comparison_table_weighted.loc['Missing/Nonclassifiable', 'First-Party Permits'] = ws.DescrStatsW(all_permits['Missing/Nonclassifiable'], weights=(1-all_permits['prop_3p'])).mean.round(mean_rounding)
    group_comparison_table_weighted.loc['Missing/Nonclassifiable', 'Third-Party Permits'] = ws.DescrStatsW(all_permits['Missing/Nonclassifiable'], weights=all_permits['prop_3p']).mean.round(mean_rounding)

    ## add in p-values for the differences
    # documentation for t-test: https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.ttest_ind_from_stats.html
    # documentation for proportions z-test: https://www.statsmodels.org/dev/generated/statsmodels.stats.proportion.proportions_ztest.html
    nobs_features = len(all_permits[~pd.isna(all_permits['n_features'])])
    group_comparison_table_weighted.loc['Features', 'p value'] = scipy.stats.ttest_ind_from_stats(mean1=ws.DescrStatsW(all_permits['n_features'], weights=(1-all_permits['prop_3p'])).mean,
                                                                                        std1=ws.DescrStatsW(all_permits['n_features'], weights=(1-all_permits['prop_3p'])).std,
                                                                                        nobs1=nobs_features,
                                                                                        mean2=ws.DescrStatsW(all_permits['n_features'], weights=all_permits['prop_3p']).mean,
                                                                                        std2=ws.DescrStatsW(all_permits['n_features'], weights=all_permits['prop_3p']).std,
                                                                                        nobs2=nobs_features,
                                                                                        equal_var=False,
                                                                                        #alternative='two-sided' #not needed because its two-sided by default
                                                                                        )[1].round(p_rounding)
    nobs_mloc = len(all_permits[~pd.isna(all_permits['n_locations'])])
    group_comparison_table_weighted.loc['Monitoring Locations', 'p value'] = scipy.stats.ttest_ind_from_stats(mean1=ws.DescrStatsW(all_permits['n_locations'], weights=(1-all_permits['prop_3p'])).mean,
                                                                                                    std1=ws.DescrStatsW(all_permits['n_locations'], weights=(1-all_permits['prop_3p'])).std,
                                                                                                    nobs1=nobs_mloc,
                                                                                                    mean2=ws.DescrStatsW(all_permits['n_locations'], weights=all_permits['prop_3p']).mean,
                                                                                                    std2=ws.DescrStatsW(all_permits['n_locations'], weights=all_permits['prop_3p']).std,
                                                                                                    nobs2=nobs_mloc,
                                                                                                    equal_var=False,
                                                                                                    #alternative='two-sided'  #not needed because its two-sided by default
                                                                                                    )[1].round(p_rounding)
    nobs_params = len(all_permits[~pd.isna(all_permits['n_value_parameters'])])
    group_comparison_table_weighted.loc['Parameters', 'p value'] = scipy.stats.ttest_ind_from_stats(mean1=ws.DescrStatsW(all_permits['n_value_parameters'], weights=(1-all_permits['prop_3p'])).mean,
                                                                                        std1=ws.DescrStatsW(all_permits['n_value_parameters'], weights=(1-all_permits['prop_3p'])).std,
                                                                                        nobs1=nobs_params,
                                                                                        mean2=ws.DescrStatsW(all_permits['n_value_parameters'], weights=all_permits['prop_3p']).mean,
                                                                                        std2=ws.DescrStatsW(all_permits['n_value_parameters'], weights=all_permits['prop_3p']).std,
                                                                                        nobs2=nobs_params,
                                                                                        equal_var=False,
                                                                                        #alternative='two-sided' #not needed because its two-sided by default
                                                                                        )[1].round(p_rounding)
    nobs_DMRs = len(all_permits[~pd.isna(all_permits['n_DMRs'])])
    group_comparison_table_weighted.loc['DMRs Submitted per Permit', 'p value'] = scipy.stats.ttest_ind_from_stats(mean1=ws.DescrStatsW(all_permits['n_DMRs'], weights=(1-all_permits['prop_3p'])).mean,
                                                                                        std1=ws.DescrStatsW(all_permits['n_DMRs'], weights=(1-all_permits['prop_3p'])).std,
                                                                                        nobs1=nobs_DMRs,
                                                                                        mean2=ws.DescrStatsW(all_permits['n_DMRs'], weights=all_permits['prop_3p']).mean,
                                                                                        std2=ws.DescrStatsW(all_permits['n_DMRs'], weights=all_permits['prop_3p']).std,
                                                                                        nobs2=nobs_DMRs,
                                                                                        equal_var=False,
                                                                                        #alternative='two-sided'  #not needed because its two-sided by default
                                                                                        )[1].round(p_rounding)
    group_comparison_table_weighted.loc['Individual', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['individual_permit_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                        ws.DescrStatsW(all_permits['individual_permit_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                                nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['General', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['general_permit_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                    ws.DescrStatsW(all_permits['general_permit_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                            nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Individual/General - Neither', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['Individual/General - Neither'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                        ws.DescrStatsW(all_permits['Individual/General - Neither'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                                nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Wastewater', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['wastewater_permit_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                        ws.DescrStatsW(all_permits['wastewater_permit_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                                nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Stormwater', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['stormwater_permit_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                        ws.DescrStatsW(all_permits['stormwater_permit_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                                nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Wastewater/Stormwater - Neither', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['Wastewater/Stormwater - Neither'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                        ws.DescrStatsW(all_permits['Wastewater/Stormwater - Neither'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                                nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Sewage', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['sewage_permit_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                    ws.DescrStatsW(all_permits['sewage_permit_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                            nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)

    group_comparison_table_weighted.loc['POTW', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['potw_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                ws.DescrStatsW(all_permits['potw_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                        nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Non-POTW', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['non_potw_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                    ws.DescrStatsW(all_permits['non_potw_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                            nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Federal', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['federal_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                    ws.DescrStatsW(all_permits['federal_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                            nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Major', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['major_permit_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                ws.DescrStatsW(all_permits['major_permit_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                            nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Minor', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['minor_permit_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                ws.DescrStatsW(all_permits['minor_permit_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                            nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Monthly', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['monthly_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                    ws.DescrStatsW(all_permits['monthly_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                            nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Quarterly', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['quarterly_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                    ws.DescrStatsW(all_permits['quarterly_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                                nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Semi-Annually', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['semiannually_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                        ws.DescrStatsW(all_permits['semiannually_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                                    nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Annually', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['annually_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                    ws.DescrStatsW(all_permits['annually_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                            nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Other Frequency', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['other_freq_flag'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                        ws.DescrStatsW(all_permits['other_freq_flag'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                                    nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Mining', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['Mining'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                    ws.DescrStatsW(all_permits['Mining'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                            nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Manufacturing', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['Manufacturing'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                        ws.DescrStatsW(all_permits['Manufacturing'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                                    nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Utilities (Wastewater, Sewage, and Water Supply)', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['Utilities (Wastewater, Sewage, and Water Supply)'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                                                            ws.DescrStatsW(all_permits['Utilities (Wastewater, Sewage, and Water Supply)'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                                                                    nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Services', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['Services'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                    ws.DescrStatsW(all_permits['Services'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                            nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Other Industry', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['Other Industry'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                                                ws.DescrStatsW(all_permits['Other Industry'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                                                        nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)
    group_comparison_table_weighted.loc['Missing/Nonclassifiable', 'p value'] = prop.proportions_ztest(count=[ws.DescrStatsW(all_permits['Missing/Nonclassifiable'], weights=(1-all_permits['prop_3p'])).mean*sum((1-all_permits['prop_3p'])),
                                                                                            ws.DescrStatsW(all_permits['Missing/Nonclassifiable'], weights=all_permits['prop_3p']).mean*sum(all_permits['prop_3p'])],
                                                                                    nobs=[len(all_permits), len(all_permits)])[1].round(p_rounding)

    group_comparison_table_weighted = group_comparison_table_weighted.replace(np.nan, '', regex=True)
    group_comparison_table_weighted= group_comparison_table_weighted.round(2).astype(str)
    group_comparison_table_weighted.to_latex(OUT_DIR/"balance_table.tex",index=True)

    group_comparison_table_split = pd.DataFrame()    
    mean_rounding = 2
    std_rounding = 2
    p_rounding = 5

    all_permits['certification_flag'] = [x == 'Yes'for x in  all_permits['certification_required']]

    first_party_permits = all_permits[all_permits['prop_3p']==0]
    third_party_permits = all_permits[all_permits['prop_3p']==1]
    mixed_permits = all_permits[(all_permits['prop_3p']>0)&(all_permits['prop_3p']<1)]

    group_comparison_table_split.loc['N', 'First-Party Permits'] = int(first_party_permits.shape[0])
    group_comparison_table_split.loc['N', 'Third-Party Permits'] = int(third_party_permits.shape[0])
    group_comparison_table_split.loc['N', 'Mixed Permits'] = int(mixed_permits.shape[0])

    # documentation for weighted descriptive stats: https://www.statsmodels.org/dev/generated/statsmodels.stats.weightstats.DescrStatsW.html
    group_comparison_table_split.loc['Features', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['n_features'] ).mean.round(mean_rounding)
    group_comparison_table_split.loc['Features', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['n_features']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Features', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['n_features']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Features (SD)', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['n_features']).std.round(std_rounding)
    group_comparison_table_split.loc['Features (SD)', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['n_features']).std.round(std_rounding)
    group_comparison_table_split.loc['Features (SD)', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['n_features']).std.round(std_rounding)

    group_comparison_table_split.loc['Features (SD)', :] = group_comparison_table_split.loc['Features (SD)', :].map(lambda x: '('+str(x)+')')

    group_comparison_table_split.loc['Monitoring Locations', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['n_locations']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Monitoring Locations', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['n_locations']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Monitoring Locations', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['n_locations']).mean.round(mean_rounding)


    group_comparison_table_split.loc['Monitoring Locations (SD)', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['n_locations']).std.round(std_rounding)
    group_comparison_table_split.loc['Monitoring Locations (SD)', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['n_locations']).std.round(std_rounding)
    group_comparison_table_split.loc['Monitoring Locations (SD)', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['n_locations']).std.round(std_rounding)

    group_comparison_table_split.loc['Monitoring Locations (SD)', :] = group_comparison_table_split.loc['Monitoring Locations (SD)', :].map(lambda x: '('+str(x)+')')

    group_comparison_table_split.loc['Parameters', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['n_value_parameters']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Parameters', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['n_value_parameters']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Parameters', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['n_value_parameters']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Parameters (SD)', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['n_value_parameters']).std.round(std_rounding)
    group_comparison_table_split.loc['Parameters (SD)', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['n_value_parameters']).std.round(std_rounding)
    group_comparison_table_split.loc['Parameters (SD)', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['n_value_parameters']).std.round(std_rounding)

    group_comparison_table_split.loc['Parameters (SD)', :] = group_comparison_table_split.loc['Parameters (SD)', :].map(lambda x: '('+str(x)+')')

    group_comparison_table_split.loc['DMRs Submitted per Permit', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['n_DMRs']).mean.round(mean_rounding)
    group_comparison_table_split.loc['DMRs Submitted per Permit', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['n_DMRs']).mean.round(mean_rounding)
    group_comparison_table_split.loc['DMRs Submitted per Permit', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['n_DMRs']).mean.round(mean_rounding)

    group_comparison_table_split.loc['DMRs Submitted per Permit (SD)', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['n_DMRs']).std.round(std_rounding)
    group_comparison_table_split.loc['DMRs Submitted per Permit (SD)', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['n_DMRs']).std.round(std_rounding)
    group_comparison_table_split.loc['DMRs Submitted per Permit (SD)', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['n_DMRs']).std.round(std_rounding)
    
    group_comparison_table_split.loc['DMRs Submitted per Permit (SD)', :] = group_comparison_table_split.loc['DMRs Submitted per Permit (SD)', :].map(lambda x: '('+str(x)+')')

    #lab certification requirements:
    group_comparison_table_split.loc['Lab Certification Required', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['certification_flag'] ).mean.round(mean_rounding)
    group_comparison_table_split.loc['Lab Certification Required', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['certification_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Lab Certification Required', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['certification_flag']).mean.round(mean_rounding)

    # individual vs. general
    group_comparison_table_split.loc['Individual', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['individual_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Individual', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['individual_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Individual', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['individual_permit_flag']).mean.round(mean_rounding)
    
    group_comparison_table_split.loc['General', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['general_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['General', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['general_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['General', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['general_permit_flag']).mean.round(mean_rounding)
    
    group_comparison_table_split.loc['Individual/General - Neither', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['Individual/General - Neither']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Individual/General - Neither', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['Individual/General - Neither']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Individual/General - Neither', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['Individual/General - Neither']).mean.round(mean_rounding)


    # wastewater vs. stormwater(though not mutually exclusive?)
    group_comparison_table_split.loc['Wastewater', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['wastewater_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Wastewater', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['wastewater_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Wastewater', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['wastewater_permit_flag']).mean.round(mean_rounding)
    
    group_comparison_table_split.loc['Stormwater', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['stormwater_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Stormwater', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['stormwater_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Stormwater', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['stormwater_permit_flag']).mean.round(mean_rounding)
    
    group_comparison_table_split.loc['Wastewater/Stormwater - Neither', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['Wastewater/Stormwater - Neither']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Wastewater/Stormwater - Neither', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['Wastewater/Stormwater - Neither']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Wastewater/Stormwater - Neither', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['Wastewater/Stormwater - Neither']).mean.round(mean_rounding)

    # sewage permit
    group_comparison_table_split.loc['Sewage', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['sewage_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Sewage', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['sewage_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Sewage', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['sewage_permit_flag']).mean.round(mean_rounding)
    
    group_comparison_table_split.loc['Sewage - Missing', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['Sewage - Missing']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Sewage - Missing', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['Sewage - Missing']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Sewage - Missing', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['Sewage - Missing']).mean.round(mean_rounding)

    # POTW vs. non-POTW vs. federal (though not sure about reliability of this field?)
    group_comparison_table_split.loc['POTW', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['potw_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['POTW', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['potw_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['POTW', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['potw_flag']).mean.round(mean_rounding)
    
    group_comparison_table_split.loc['Non-POTW', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['non_potw_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Non-POTW', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['non_potw_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Non-POTW', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['non_potw_flag']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Federal', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['federal_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Federal', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['federal_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Federal', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['federal_flag']).mean.round(mean_rounding)

    group_comparison_table_split.loc['POTW/Non-POTW/Federal - Missing', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['POTW/Non-POTW/Federal - Missing']).mean.round(mean_rounding)
    group_comparison_table_split.loc['POTW/Non-POTW/Federal - Missing', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['POTW/Non-POTW/Federal - Missing']).mean.round(mean_rounding)
    group_comparison_table_split.loc['POTW/Non-POTW/Federal - Missing', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['POTW/Non-POTW/Federal - Missing']).mean.round(mean_rounding)

    # major vs. minor
    group_comparison_table_split.loc['Major', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['major_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Major', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['major_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Major', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['major_permit_flag']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Minor', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['minor_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Minor', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['minor_permit_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Minor', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['minor_permit_flag']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Major/Minor - Missing', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['Major/Minor - Missing']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Major/Minor - Missing', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['Major/Minor - Missing']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Major/Minor - Missing', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['Major/Minor - Missing']).mean.round(mean_rounding)

    # reporting frequency
    group_comparison_table_split.loc['Monthly', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['monthly_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Monthly', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['monthly_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Monthly', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['monthly_flag']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Quarterly', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['quarterly_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Quarterly', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['quarterly_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Quarterly', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['quarterly_flag']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Semi-Annually', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['semiannually_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Semi-Annually', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['semiannually_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Semi-Annually', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['semiannually_flag']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Annually', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['annually_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Annually', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['annually_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Annually', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['annually_flag']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Other Frequency', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['other_freq_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Other Frequency', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['other_freq_flag']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Other Frequency', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['other_freq_flag']).mean.round(mean_rounding)

    # SIC code category
    group_comparison_table_split.loc['Mining', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['Mining']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Mining', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['Mining']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Mining', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['Mining']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Manufacturing', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['Manufacturing']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Manufacturing', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['Manufacturing']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Manufacturing', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['Manufacturing']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Utilities (Wastewater, Sewage, and Water Supply)', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['Utilities (Wastewater, Sewage, and Water Supply)']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Utilities (Wastewater, Sewage, and Water Supply)', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['Utilities (Wastewater, Sewage, and Water Supply)']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Utilities (Wastewater, Sewage, and Water Supply)', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['Utilities (Wastewater, Sewage, and Water Supply)']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Services', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['Services']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Services', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['Services']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Services', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['Services']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Other Industry', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['Other Industry']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Other Industry', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['Other Industry']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Other Industry', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['Other Industry']).mean.round(mean_rounding)

    group_comparison_table_split.loc['Missing/Nonclassifiable', 'First-Party Permits'] = ws.DescrStatsW(first_party_permits['Missing/Nonclassifiable']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Missing/Nonclassifiable', 'Third-Party Permits'] = ws.DescrStatsW(third_party_permits['Missing/Nonclassifiable']).mean.round(mean_rounding)
    group_comparison_table_split.loc['Missing/Nonclassifiable', 'Mixed Permits'] = ws.DescrStatsW(mixed_permits['Missing/Nonclassifiable']).mean.round(mean_rounding)

    ## add in p-values for the differences
    # documentation for t-test: https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.ttest_ind_from_stats.html
    # documentation for proportions z-test: https://www.statsmodels.org/dev/generated/statsmodels.stats.proportion.proportions_ztest.html
    nobs_features_1p = len(first_party_permits[~pd.isna(first_party_permits['n_features'])])
    nobs_features_3p = len(third_party_permits[~pd.isna(third_party_permits['n_features'])])
    group_comparison_table_split.loc['Features', 'p value'] = scipy.stats.ttest_ind_from_stats(mean1=ws.DescrStatsW(first_party_permits['n_features']).mean,
                                                                                        std1=ws.DescrStatsW(first_party_permits['n_features']).std,
                                                                                        nobs1=nobs_features_1p,
                                                                                        mean2=ws.DescrStatsW(third_party_permits['n_features']).mean,
                                                                                        std2=ws.DescrStatsW(third_party_permits['n_features']).std,
                                                                                        nobs2=nobs_features_3p,
                                                                                        equal_var=False,
                                                                                        #alternative='two-sided' #not needed because its two-sided by default
                                                                                        )[1].round(p_rounding)
    nobs_mloc_1p = len(first_party_permits[~pd.isna(first_party_permits['n_locations'])])
    nobs_mloc_3p = len(third_party_permits[~pd.isna(third_party_permits['n_locations'])])
    group_comparison_table_split.loc['Monitoring Locations', 'p value'] = scipy.stats.ttest_ind_from_stats(mean1=ws.DescrStatsW(first_party_permits['n_locations']).mean,
                                                                                                    std1=ws.DescrStatsW(first_party_permits['n_locations']).std,
                                                                                                    nobs1=nobs_mloc_1p,
                                                                                                    mean2=ws.DescrStatsW(third_party_permits['n_locations']).mean,
                                                                                                    std2=ws.DescrStatsW(third_party_permits['n_locations']).std,
                                                                                                    nobs2=nobs_mloc_3p,
                                                                                                    equal_var=False,
                                                                                                    #alternative='two-sided'  #not needed because its two-sided by default
                                                                                                    )[1].round(p_rounding)
    nobs_params_1p = len(first_party_permits[~pd.isna(first_party_permits['n_value_parameters'])])
    nobs_params_3p = len(third_party_permits[~pd.isna(third_party_permits['n_value_parameters'])])

    group_comparison_table_split.loc['Parameters', 'p value'] = scipy.stats.ttest_ind_from_stats(mean1=ws.DescrStatsW(first_party_permits['n_value_parameters']).mean,
                                                                                        std1=ws.DescrStatsW(first_party_permits['n_value_parameters']).std,
                                                                                        nobs1=nobs_params_1p,
                                                                                        mean2=ws.DescrStatsW(third_party_permits['n_value_parameters']).mean,
                                                                                        std2=ws.DescrStatsW(third_party_permits['n_value_parameters']).std,
                                                                                        nobs2=nobs_params_3p,
                                                                                        equal_var=False,
                                                                                        #alternative='two-sided' #not needed because its two-sided by default
                                                                                        )[1].round(p_rounding)
    nobs_DMRs_1p = len(first_party_permits[~pd.isna(first_party_permits['n_DMRs'])])
    nobs_DMRs_3p = len(third_party_permits[~pd.isna(third_party_permits['n_DMRs'])])

    group_comparison_table_split.loc['DMRs Submitted per Permit', 'p value'] = scipy.stats.ttest_ind_from_stats(mean1=ws.DescrStatsW(first_party_permits['n_DMRs']).mean,
                                                                                        std1=ws.DescrStatsW(first_party_permits['n_DMRs']).std,
                                                                                        nobs1=nobs_DMRs_1p,
                                                                                        mean2=ws.DescrStatsW(third_party_permits['n_DMRs']).mean,
                                                                                        std2=ws.DescrStatsW(third_party_permits['n_DMRs']).std,
                                                                                        nobs2=nobs_DMRs_3p,
                                                                                        equal_var=False,
                                                                                        #alternative='two-sided'  #not needed because its two-sided by default
                                                                                        )[1].round(p_rounding)
    
    group_comparison_table_split.loc['Lab Certification Required', 'p value'] = prop.proportions_ztest(count=[first_party_permits['certification_flag'].sum(),
                                                                                        third_party_permits['certification_flag'].sum()],
                                                                                nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    
    group_comparison_table_split.loc['Individual', 'p value'] = prop.proportions_ztest(count=[first_party_permits['individual_permit_flag'].sum(),
                                                                                        third_party_permits['individual_permit_flag'].sum()],
                                                                                nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['General', 'p value'] = prop.proportions_ztest(count=[first_party_permits['general_permit_flag'].sum(),
                                                                                    third_party_permits['general_permit_flag'].sum()],
                                                                            nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Individual/General - Neither', 'p value'] = prop.proportions_ztest(count=[first_party_permits['Individual/General - Neither'].sum(),
                                                                                        third_party_permits['Individual/General - Neither'].sum()],
                                                                                nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Wastewater', 'p value'] = prop.proportions_ztest(count=[first_party_permits['wastewater_permit_flag'].sum(),
                                                                                        third_party_permits['wastewater_permit_flag'].sum()],
                                                                                nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Stormwater', 'p value'] = prop.proportions_ztest(count=[first_party_permits['stormwater_permit_flag'].sum(),
                                                                                        third_party_permits['stormwater_permit_flag'].sum()],
                                                                                nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Wastewater/Stormwater - Neither', 'p value'] = prop.proportions_ztest(count=[first_party_permits['Wastewater/Stormwater - Neither'].sum(),
                                                                                        third_party_permits['Wastewater/Stormwater - Neither'].sum()],
                                                                                nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Sewage', 'p value'] = prop.proportions_ztest(count=[first_party_permits['sewage_permit_flag'].sum(),
                                                                                    third_party_permits['sewage_permit_flag'].sum()],
                                                                            nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)

    group_comparison_table_split.loc['POTW', 'p value'] = prop.proportions_ztest(count=[first_party_permits['potw_flag'].sum(),
                                                                                third_party_permits['potw_flag'].sum()],
                                                                        nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Non-POTW', 'p value'] = prop.proportions_ztest(count=[first_party_permits['non_potw_flag'].sum(),
                                                                                    third_party_permits['non_potw_flag'].sum()],
                                                                            nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Federal', 'p value'] = prop.proportions_ztest(count=[first_party_permits['federal_flag'].sum(),
                                                                                    third_party_permits['federal_flag'].sum()],
                                                                            nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Major', 'p value'] = prop.proportions_ztest(count=[first_party_permits['major_permit_flag'].sum(),
                                                                                third_party_permits['major_permit_flag'].sum()],
                                                                            nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Minor', 'p value'] = prop.proportions_ztest(count=[first_party_permits['minor_permit_flag'].sum(),
                                                                                third_party_permits['minor_permit_flag'].sum()],
                                                                            nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Monthly', 'p value'] = prop.proportions_ztest(count=[first_party_permits['monthly_flag'].sum(),
                                                                                    third_party_permits['monthly_flag'].sum()],
                                                                            nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Quarterly', 'p value'] = prop.proportions_ztest(count=[first_party_permits['quarterly_flag'].sum(),
                                                                                    third_party_permits['quarterly_flag'].sum()],
                                                                                nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Semi-Annually', 'p value'] = prop.proportions_ztest(count=[first_party_permits['semiannually_flag'].sum(),
                                                                                        third_party_permits['semiannually_flag'].sum()],
                                                                                    nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Annually', 'p value'] = prop.proportions_ztest(count=[first_party_permits['annually_flag'].sum(),
                                                                                    third_party_permits['annually_flag'].sum()],
                                                                            nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Other Frequency', 'p value'] = prop.proportions_ztest(count=[first_party_permits['other_freq_flag'].sum(),
                                                                                        third_party_permits['other_freq_flag'].sum()],
                                                                                    nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Mining', 'p value'] = prop.proportions_ztest(count=[first_party_permits['Mining'].sum(),
                                                                                    third_party_permits['Mining'].sum()],
                                                                            nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Manufacturing', 'p value'] = prop.proportions_ztest(count=[first_party_permits['Manufacturing'].sum(),
                                                                                        third_party_permits['Manufacturing'].sum()],
                                                                                    nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Utilities (Wastewater, Sewage, and Water Supply)', 'p value'] = prop.proportions_ztest(count=[first_party_permits['Utilities (Wastewater, Sewage, and Water Supply)'].sum(),
                                                                                                                            third_party_permits['Utilities (Wastewater, Sewage, and Water Supply)'].sum()],
                                                                                                                    nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Services', 'p value'] = prop.proportions_ztest(count=[first_party_permits['Services'].sum(),
                                                                                    third_party_permits['Services'].sum()],
                                                                            nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Other Industry', 'p value'] = prop.proportions_ztest(count=[first_party_permits['Other Industry'].sum(),
                                                                                                                third_party_permits['Other Industry'].sum()],
                                                                                                        nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)
    group_comparison_table_split.loc['Missing/Nonclassifiable', 'p value'] = prop.proportions_ztest(count=[first_party_permits['Missing/Nonclassifiable'].sum(),
                                                                                            third_party_permits['Missing/Nonclassifiable'].sum()],
                                                                                    nobs=[len(first_party_permits), len(third_party_permits)])[1].round(p_rounding)

    group_comparison_table_split = group_comparison_table_split.replace(np.nan, '', regex=True)
    group_comparison_table_split= group_comparison_table_split.round(2).astype(str)
    group_comparison_table_split[['First-Party Permits', 'Mixed Permits', 'Third-Party Permits','p value']].to_latex(OUT_DIR/"balance_table_separated.tex",index=True)


if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('config_file', default=None)
    args = parser.parse_args()
    # read in configured parameters
    with open(args.config_file, 'r') as file:
        configs = yaml.safe_load(file)
    main(configs)