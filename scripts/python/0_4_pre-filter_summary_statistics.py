import matplotlib
matplotlib.use('agg')
import matplotlib.pyplot as plt
import seaborn as sns
import os
import numpy as np
import pandas as pd
import datetime as dt
from datetime import datetime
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

sns.set_theme()
sns.set_context("talk")
sns.set_style("whitegrid", {'axes.grid' : False})

def main(configs):
    import warnings
    warnings.simplefilter(action='ignore', category=FutureWarning)
    STATES = list(set(configs['states']))
    PROJECT_DIR = os.path.expanduser(Path(configs['project_directory']))  # expands '~' in path if necessary
    OUT_DIR = Path(configs['output_directory'])/'summary_statistics_pre-filters'
    # if the directory for the results doesn't exist, create it
    if not os.path.exists(OUT_DIR):
            os.makedirs(OUT_DIR)
    
    start_date = datetime.strptime(configs['start_date'], '%m-%d-%Y').date()
    end_date = datetime.strptime(configs['end_date'], '%m-%d-%Y').date()
    
    icis_facilities = pd.read_csv(Path(configs['shared_data_directory']) / 'icis_facilities.csv', low_memory=False)
    icis_permits = pd.read_csv(Path(configs['shared_data_directory']) / 'icis_permits.csv', low_memory=False)
    icis_permits_latest_versions = icis_permits[icis_permits['latest_version_flag'] == True]

    epa_flags = pd.read_csv(Path(configs['shared_data_directory']) / 'dmr_integrity_summary_ext_20200908.csv', low_memory=False)
    epa_flags = pd.pivot_table(epa_flags, index='ID', columns=['TEST'], values='COUNT')

    sic_codes = pd.read_csv(Path(configs['shared_data_directory']) / 'npdes_sics.csv', low_memory=False)
    sic_codes['sic_category'] = sic_codes['sic_code'].apply(lambda x: get_sic_category(x))

    #netDMR users
    users = []
    for f in os.listdir(Path(configs['shared_data_directory']) / 'EPA_netdmr_metadata'/'users'):
        users.append(pd.read_excel(Path(configs['shared_data_directory'])/ 'EPA_netdmr_metadata'/'users'/f, engine='openpyxl'))

    users = pd.concat(users, ignore_index=True)
    #post labeling of users as 1p vs 3p
    users_coded = pd.read_csv(Path(configs['output_directory'])/'netdmr_users_coded.csv')
    
    #separate out permits and users that are not coded  
    uncertain_permits_file = os.path.join(configs['output_directory'],configs['uncertain_permits_file'])
    uncertain_permits = pd.read_csv(uncertain_permits_file)
    
     ## state lab certification policies
    lab_cert_reqs = pd.read_csv(Path(configs['shared_data_directory']) / 'lab_certification_requirements_clean.csv', low_memory=False)
    #we code "Uncertain" NPDES certification labels as "Yes" to be safe
    lab_cert_reqs['certification_required'] = ["No" if x == 'No' else "Yes" for x in lab_cert_reqs['NPDES cert (nic label)']]
    state_abbrev = pd.read_csv(Path(configs['shared_data_directory']) / 'state_abbreviations.csv')
    lab_cert_reqs = lab_cert_reqs.merge(state_abbrev, left_on = 'Jurisdiction', right_on = 'State')
    lab_cert_reqs['State'] = lab_cert_reqs['Postal Abbr.']

    ##ORIGINAL DMR FROM ICIS
    col_unique = ["npdes_permit_id", "permit_state",
    "monitoring_period_end_date",
    "monitoring_location_code",
    "nmbr_of_report",
    # discharge point
    "perm_feature_nmbr", "perm_feature_type_code",
    # account for different versions of a DMR
    "nmbr_of_submission"]
    dmr_matrix = []
    for state in tqdm(STATES):
        icis_dmr = pd.read_csv(Path(configs['shared_data_directory'])/"Oct2023-ICIS-NPDES" / f"{state}_ICIS-NPDES.csv",low_memory=False).drop_duplicates()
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
        icis_dmr = icis_dmr[(icis_dmr['monitoring_period_end_date'] >= start_date) &
                        (icis_dmr['monitoring_period_end_date'] <= end_date)]
    
        submission_metadata = pd.read_csv(os.path.join(PROJECT_DIR,configs['output_directory'], state,
                                        state+ "_submissions_with_identification.csv"))
            
        submission_metadata['MPED_DT'] = pd.to_datetime(submission_metadata['MPED_DT'], format="%d-%b-%y").dt.date
        submission_metadata['SUBMITTED_DT'] = pd.to_datetime(submission_metadata['SUBMITTED_DT'], format="%d-%b-%y").dt.date
        submission_metadata['netdmr_dummy'] = 1

        submission_metadata_clean = submission_metadata.sort_values("lab_name", ascending=False)
        submission_metadata_clean = submission_metadata_clean.drop_duplicates(subset=submission_metadata_clean.columns.difference(['lab_name']))
        submission_metadata_clean = submission_metadata_clean[["PERMIT_CD", "SUBMITTED_DT",
                                                "MPED_DT", "FEATURE_TXT",
                                                "DESIGNATOR_TXT",
                                                "submission_origin",
                                                "lab_name",
                                                "identification_source"]].drop_duplicates()
        submission_metadata_clean = submission_metadata_clean.sort_values("lab_name", ascending=False).drop_duplicates(subset = ['PERMIT_CD', 'SUBMITTED_DT', 'MPED_DT', 'FEATURE_TXT', 'DESIGNATOR_TXT'])
        submission_metadata_clean = submission_metadata_clean.rename({ "PERMIT_CD": "npdes_permit_id",
                                                    "SUBMITTED_DT": "value_received_date",
                                                    "MPED_DT": "monitoring_period_end_date",
                                                    "FEATURE_TXT": "perm_feature_nmbr",
                                                    "DESIGNATOR_TXT": "limit_set_designator"}, axis = 1)
        matched_submission_metadata = icis_dmr.merge(submission_metadata_clean,
                                                on = ["npdes_permit_id",
                                                    "value_received_date",
                                                    "monitoring_period_end_date",
                                                    "perm_feature_nmbr",
                                                "limit_set_designator"], how='left')
        first_party_permits = pd.read_csv(Path(configs['output_directory'])/"first_party_permits.csv")
        first_party_permits['netdmr_1p_dummy'] =1

        matched_submission_metadata = matched_submission_metadata.merge(first_party_permits.rename({"PERMIT_CD": "npdes_permit_id"}, axis=1), on ="npdes_permit_id", how="left")

        matched_submission_metadata_cleaned = matched_submission_metadata.copy()[[ 'npdes_permit_id', 'permit_state',
                                                                                    'perm_feature_nmbr',
                                                                                    'perm_feature_type_code',
                                                                                    'parameter_code', 'parameter_desc', 'value_type_code', 'dmr_value_nmbr',
                                                                                    'statistical_base_code',
                                                                                    'nmbr_of_submission',
                                                                                    'monitoring_period_end_date', 'monitoring_location_code', 'nmbr_of_report',
                                                                                    'submission_origin',
                                                                                    'lab_name', 'netdmr_1p_dummy',  
                                                                                    'identification_source', 'limit_unit_desc', 'nodi_code',
                                                                                    'dmr_value_qualifier_code', 'limit_value_nmbr', 'optional_monitoring_flag', 'limit_type_code',
                                                                                    'dmr_submission_id', 'dmr_value_id', 'parameter_id']]
        matched_submission_metadata_cleaned['submission_origin'] = np.where(matched_submission_metadata_cleaned.groupby('dmr_submission_id')['submission_origin'].transform(lambda x: any(x == 'Lab')),
                                                                            "Lab", matched_submission_metadata_cleaned['submission_origin'])
        matched_submission_metadata_cleaned['lab_name'] = np.where(matched_submission_metadata_cleaned.groupby('dmr_submission_id')['submission_origin'].transform(lambda x: any(x == 'Lab')),
                                                                            matched_submission_metadata_cleaned.groupby('dmr_submission_id')['lab_name'].transform(lambda x: x.sort_values(na_position='last').iloc[0]), None)
        matched_submission_metadata_cleaned['identification_source'] = np.where(matched_submission_metadata_cleaned.groupby('dmr_submission_id')['identification_source'].transform(lambda x: any(x == 'Manually coded at least one user')),
                                                                            'Manually coded at least one user', matched_submission_metadata_cleaned['identification_source'])

        matched_submission_metadata_cleaned['submission_origin'] = ['Permittee' if x['netdmr_1p_dummy'] == 1 & pd.isna(x['submission_origin']) else x['submission_origin'] for i, x in matched_submission_metadata_cleaned.iterrows()]
        matched_submission_metadata_cleaned['identification_source'] = ['First-party-only NetDMR permit' if x['netdmr_1p_dummy'] == 1 & pd.isna(x['identification_source']) else x['identification_source'] for i, x in matched_submission_metadata_cleaned.iterrows()]

        ### how many dmrs do not have nodi codes?
        matched_submission_metadata_cleaned['dmr_value_nmbr'] = [x['dmr_value_nmbr'] if pd.isna(x['nodi_code']) else None for i, x in matched_submission_metadata_cleaned.iterrows()]
        matched_submission_metadata_cleaned = matched_submission_metadata_cleaned.groupby('dmr_submission_id').filter(lambda x: sum(pd.isna(x['nodi_code'])) >= 1)
        
        ### how many DMRs have the right number of non-NA values?
        matched_submission_metadata_cleaned = matched_submission_metadata_cleaned.groupby('dmr_submission_id').filter(lambda x: sum(~pd.isna(x['dmr_value_nmbr'])) >= 1)

        ### how many dmrs are above 0?
        matched_submission_metadata_cleaned['dmr_value_nmbr'] = [x['dmr_value_nmbr'] if x['dmr_value_nmbr'] > 0 else None for i, x in matched_submission_metadata_cleaned.iterrows()]
        matched_submission_metadata_cleaned = matched_submission_metadata_cleaned.groupby('dmr_submission_id').filter(lambda x: sum(~pd.isna(x['dmr_value_nmbr'])) >= 1)

        #now how many have submission metadata?
        matched_submission_metadata_cleaned = matched_submission_metadata_cleaned[~pd.isna(matched_submission_metadata_cleaned['submission_origin'])]
        matched_submission_metadata_cleaned = matched_submission_metadata_cleaned[~matched_submission_metadata_cleaned['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD'])]

        matched_submission_metadata_cleaned = matched_submission_metadata_cleaned.merge(icis_permits_latest_versions[['npdes_permit_id', 'major_permit_flag', 'general_permit_flag', 'stormwater_permit_flag', 'wastewater_permit_flag']], on='npdes_permit_id')
        state_dmr_matrix = matched_submission_metadata_cleaned.groupby(col_unique).agg(submission_origin = ('submission_origin', 'first'),
                        major_permit_flag = ('major_permit_flag', 'first'),
                        general_permit_flag = ('general_permit_flag', 'first'),
                        stormwater_permit_flag = ('stormwater_permit_flag', 'first'),
                        wastewater_permit_flag = ('wastewater_permit_flag', 'first'),
                        n_params = ('dmr_value_nmbr', lambda x: len(x)),
                        n_value_params = ('dmr_value_nmbr', lambda x: sum(~pd.isna(x))),
                        n_na_params = ('dmr_value_nmbr', lambda x: sum(pd.isna(x)))).reset_index()
        dmr_matrix.append(state_dmr_matrix)
    dmr_matrix = pd.concat(dmr_matrix, ignore_index=True)
    ## now we proceed to make descriptive stats with this limited filtering
    n_DMRs = 0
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
                        'submission_source',
                        'major_minor',
                        'permit_type',
                        'wastewater',
                        'stormwater',
                        'permit_state']]
    permits.rename(columns={'permit_state': 'state'}, inplace=True)
    sic_categories_all = sic_codes.sort_values(['npdes_permit_id', 'primary_indicator_flag'], ascending=False).groupby('npdes_permit_id').first().reset_index()[['npdes_permit_id', 'sic_category']]
    other_categories = ["Agriculture, Forestry, and Fishing",
                     "Transportation and Communications", 
                     "Utilities (Other)",
                     "Trade, Retail, Finance, Insurance, and Real Estate",
                     "Public Administration",
                     "Construction",
                     "Multiple"]
    sic_categories_all['sic_category'] = [x if not x in other_categories else 'Other Industry' for x in sic_categories_all['sic_category'] ]
    all_permits = permits.merge(icis_permits_latest_versions, how='left', left_on='npdes_permit_id', right_on='npdes_permit_id')#.drop('npdes_permit_id', axis='columns')
    all_permits = all_permits.merge(sic_categories_all, how='left', left_on='npdes_permit_id', right_on='npdes_permit_id')#.drop('npdes_permit_id', axis='columns')
    all_permits['Individual/General - Neither'] = np.where((all_permits['individual_permit_flag'] == 0) & (all_permits['general_permit_flag'] == 0), 1, 0)
    all_permits['Wastewater/Stormwater - Neither'] = np.where((all_permits['wastewater_permit_flag'] == 0) & (all_permits['stormwater_permit_flag'] == 0), 1, 0)
    all_permits['Sewage - Missing'] = np.where(pd.isna(all_permits['sewage_permit_flag']), 1, 0)
    all_permits['potw_flag'] = np.where(all_permits['facility_type_indicator'] == 'POTW', 1, 0)
    all_permits['non_potw_flag'] = np.where(all_permits['facility_type_indicator'] == 'NON-POTW', 1, 0)
    all_permits['federal_flag'] = np.where(all_permits['facility_type_indicator'] == 'FEDERAL', 1, 0)
    all_permits['POTW/Non-POTW/Federal - Missing'] = np.where(pd.isna(all_permits['facility_type_indicator']), 1, 0)
    all_permits['minor_permit_flag'] = np.where(all_permits['major_permit_flag'] == 1, 0, 1)
    all_permits['Major/Minor - Missing'] = np.where(pd.isna(all_permits['major_permit_flag']), 1, 0)
    all_permits['monthly_flag'] = np.where(all_permits['reporting_frequency'] == 1, 1, 0)
    all_permits['quarterly_flag'] = np.where(all_permits['reporting_frequency'] == 3, 1, 0)
    all_permits['semiannually_flag'] = np.where(all_permits['reporting_frequency'] == 6, 1, 0)
    all_permits['annually_flag'] = np.where(all_permits['reporting_frequency'] == 12, 1, 0)
    all_permits['other_freq_flag'] = np.where((all_permits['reporting_frequency'] != 1) &
                                                (all_permits['reporting_frequency'] != 3) &
                                                (all_permits['reporting_frequency'] != 6) &
                                                (all_permits['reporting_frequency'] != 12), 1, 0)
    all_permits['Manufacturing'] = np.where(all_permits['sic_category'] == 'Manufacturing', 1, 0)
    all_permits['Mining'] = np.where(all_permits['sic_category'] == 'Mining', 1, 0)
    all_permits['Utilities (Wastewater, Sewage, and Water Supply)'] = np.where(all_permits['sic_category'] == 'Utilities (Wastewater, Sewage, and Water Supply)', 1, 0)
    all_permits['Services'] = np.where(all_permits['sic_category'] == 'Services', 1, 0)
    all_permits['Other Industry'] = np.where(all_permits['sic_category'] == 'Other Industry', 1, 0)
    all_permits['Missing/Nonclassifiable'] = np.where((all_permits['sic_category'] == 'Nonclassifiable') | (pd.isna(all_permits['sic_category'])), 1, 0)

    #State-level summary statistics across permits.
    state_row = pd.DataFrame()
    # for each permit within the state, get stats - so we'll do stats across permits
    permit_level_dmr_stats = dmr_matrix.groupby(['npdes_permit_id']).agg(n_value_parameters = ('n_value_params', 'mean'),  # number of non-NA params.
                                                                        n_tot_parameters = ('n_params', 'mean'),  # total number of params.
                                                                        permit_state = ('permit_state', 'first'),
                                                                        n_features = ('perm_feature_nmbr', 'nunique'),
                                                                        #n_dmrs = ('npdes_permit_id',  'size')
                                                                        ).reset_index()
    permit_level_dmr_stats = permit_level_dmr_stats.merge(permits[['npdes_permit_id', 'n_DMRs', 'prop_3p', 'majority_submission_origin']], how='left', on='npdes_permit_id')
    
    permit_level_dmr_stats['permit_all_3p'] = np.where(permit_level_dmr_stats['prop_3p'] == 1, True, False)
    permit_level_dmr_stats['permit_all_1p'] = np.where(permit_level_dmr_stats['prop_3p'] == 0, True, False)
    permit_level_dmr_stats['permit_mixed'] = np.where((permit_level_dmr_stats['prop_3p'] < 1)&(permit_level_dmr_stats['prop_3p'] > 0), True, False)
    # weighting each permit equally, using each permit having any lab as 3p flag, using any 1p as 1p flag
    all_states_permit_level_separate = None
    for state in tqdm(STATES):
        state_row = pd.DataFrame()  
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
        state_row['mean_n_features'] = [state_permit_level_stats['n_features'].mean()]
        state_row['sd_n_features'] = [state_permit_level_stats['n_features'].std()]
        state_row['mean_n_features_3p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_3p']]['n_features'].mean()]
        state_row['sd_n_features_3p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_3p']]['n_features'].std()]
        state_row['mean_n_features_1p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_1p']]['n_features'].mean()]
        state_row['sd_n_features_1p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_1p']]['n_features'].std()]
        state_row['mean_n_features_mixed'] = [state_permit_level_stats[state_permit_level_stats['permit_mixed']]['n_features'].mean()]
        state_row['sd_n_features_mixed'] = [state_permit_level_stats[state_permit_level_stats['permit_mixed']]['n_features'].std()]
        state_row['mean_n_DMRs'] = [state_permit_level_stats['n_DMRs'].mean()]
        state_row['sd_n_DMRs'] = [state_permit_level_stats['n_DMRs'].std()]
        state_row['mean_n_DMRs_3p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_3p']]['n_DMRs'].mean()]
        state_row['sd_n_DMRs_3p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_3p']]['n_DMRs'].std()]
        state_row['mean_n_DMRs_1p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_1p']]['n_DMRs'].mean()]
        state_row['sd_n_DMRs_1p'] = [state_permit_level_stats[state_permit_level_stats['permit_all_1p']]['n_DMRs'].std()]
        state_row['mean_n_DMRs_mixed'] = [state_permit_level_stats[state_permit_level_stats['permit_mixed']]['n_DMRs'].mean()]
        state_row['sd_n_DMRs_mixed'] = [state_permit_level_stats[state_permit_level_stats['permit_mixed']]['n_DMRs'].std()]
        
        # add state-level stats to multi-state table
        if all_states_permit_level_separate is None:
            all_states_permit_level_separate = state_row
        else:   
            all_states_permit_level_separate = pd.concat([all_states_permit_level_separate, state_row], ignore_index=True)

    #merge in lab certification requirements:
    all_states_permit_level_separate = all_states_permit_level_separate.merge(lab_cert_reqs, left_on= 'state', right_on = 'State')

    #format state-level summary stats for table:
    all_states_permit_level_separate.to_csv(OUT_DIR / 'state_statistics_separated.csv')
    
    state_summary_table_for_paper = pd.DataFrame()
    mean_rounding = 2
    std_rounding = 2
    p_rounding = 2
    for i, row in all_states_permit_level_separate.iterrows():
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

    state_summary_table_for_paper['Permits'] = state_summary_table_for_paper['Permits'].astype(int)
    state_summary_table_for_paper['First-Party Permits'] = state_summary_table_for_paper['First-Party Permits'].astype(int)
    state_summary_table_for_paper['Third-Party Permits'] = state_summary_table_for_paper['Third-Party Permits'].astype(int)
    state_summary_table_for_paper['Mixed Permits'] = state_summary_table_for_paper['Mixed Permits'].astype(int)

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
    state_summary_table_for_paper[list_cols].sort_values([ "Third-Party Permits", "Proportion Using Third Parties"], ascending=False).to_latex(OUT_DIR/"state_summary_table_separated.tex",index=False)
    state_order = state_summary_table_for_paper.sort_values(["Third-Party Permits", "Proportion Using Third Parties"], ascending=False)['State']
    state_order = pd.concat([state_order, pd.Series(['Nationwide'])], ignore_index=True)
    palette = ['#1f77b4', '#2ca02c','#ff7f0e']
    #copy the whole dataframe with the state "nationwide" to calculate and plot total stats
    all_permits_total = all_permits.copy()
    all_permits_total['state'] = 'Nationwide'
    all_permits_total['certification_required'] = 'N/A'
    all_permits_total = pd.concat([all_permits, all_permits_total], ignore_index=True)
    all_permits_total['state'] = pd.Categorical(all_permits_total['state'], categories=state_order.iloc[::-1], ordered=True)
    all_permits_total['state_code'] = all_permits_total['state'].cat.codes
    state_labels = dict(enumerate(all_permits_total['state'].cat.categories)) #create mapping to and from numeric state codes
    all_permits_total = all_permits_total.rename(columns={'n_features':'Permit Features',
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
            palette = palette,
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
    sns.histplot(
            data = all_permits_total[all_permits_total['State']!= 'Nationwide'],
            y = 'state_code',
            hue='Submission Source',
            hue_order = ['First-party', 'Mixed', 'Third-party'],
            palette = palette,
            stat= 'percent',
            multiple = 'stack',
            discrete=True,
            ax = ax)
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
    for i, patch in enumerate(ax.legend_.get_patches()):
        patch.set_hatch(patterns[i])
        patch.set_edgecolor('black')
        patch.set_linewidth(0.5)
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
                      markers = ['o', 's', 'D'], 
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
                      markers = ['o', 'D'], 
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
                      markers = ['o', 's', 'D'], 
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
                      markers = ['o', 's', 'D'], 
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
                      markers = ['o', 's', 'D'], 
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
        markers = ['o', 's', 'D'],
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

    ###Table 2 Balance table for permit characteristics
    #one industry category per permit
    group_comparison_table_split = pd.DataFrame()    
    mean_rounding = 2
    std_rounding = 2
    p_rounding = 5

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
    group_comparison_table_split[['First-Party Permits', 'Third-Party Permits','p value', 'Mixed Permits']].to_latex(OUT_DIR/"balance_table_separated.tex",index=True)


if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('config_file', default=None)
    args = parser.parse_args()
    # read in configured parameters
    with open(args.config_file, 'r') as file:
        configs = yaml.safe_load(file)
    main(configs)