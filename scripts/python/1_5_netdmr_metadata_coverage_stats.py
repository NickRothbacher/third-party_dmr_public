import os, yaml
import pandas as pd
import numpy as np
import datetime as dt
from tqdm.notebook import tqdm
import seaborn as sns
import matplotlib.pyplot as plt
from matplotlib import dates
from argparse import ArgumentParser


def main(config):
    root = config['project_directory']
    shared_data_dir = config['shared_data_directory']
    states = config['states']
    other_states = ['AK', 'DC', 'HI', 'PR', 'NH', 'CT', 'RI', 'ME', 'NM','UT', 'ID', 'OR', 'SD', 'MT', 'NE']
    col_unique = ["npdes_permit_id", "permit_state",
    "monitoring_period_end_date",
    "monitoring_location_code",
    "nmbr_of_report",
    "perm_feature_nmbr", "perm_feature_type_code",
    "nmbr_of_submission"]
    dmrs_by_ym_state = []
    dmrs_by_ym_permit = []
    for state in tqdm(states):
        icis_npdes = pd.read_csv(os.path.join(shared_data_dir, 'Oct2023-ICIS-NPDES', state+'_ICIS-NPDES.csv'), low_memory=False)
        icis_dmr = icis_npdes.drop_duplicates()
        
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
        #data cleanliness filters:
        icis_dmr = icis_dmr[pd.isna(icis_dmr['nodi_code'])]
        icis_dmr = icis_dmr[~pd.isna(icis_dmr['dmr_value_nmbr'])]
        icis_dmr = icis_dmr[icis_dmr['dmr_value_nmbr'] > 0]
        icis_dmr = icis_dmr.groupby('dmr_submission_id').filter(lambda x: len(x) >= 5)

        #apply the netDMR metadata:
        submission_metadata = pd.read_csv(os.path.join(config['output_directory'], state,
                                        state+ "_submissions_with_identification.csv"))
            
        submission_metadata['MPED_DT'] = pd.to_datetime(submission_metadata['MPED_DT'], format="%d-%b-%y").dt.date
        submission_metadata['SUBMITTED_DT'] = pd.to_datetime(submission_metadata['SUBMITTED_DT'], format="%d-%b-%y").dt.date
        submission_metadata_clean = submission_metadata.sort_values("lab_name", ascending=False)
        submission_metadata_clean = submission_metadata_clean.drop_duplicates(subset=submission_metadata_clean.columns.difference(['lab_name']))
        submission_metadata_clean = submission_metadata_clean[["PERMIT_CD", "SUBMITTED_DT",
                                                "MPED_DT", "FEATURE_TXT",
                                                "DESIGNATOR_TXT",
                                                "submission_origin",
                                                "lab_name",
                                                "identification_source"
                                                ]].drop_duplicates()
        submission_metadata_clean = submission_metadata_clean.sort_values("lab_name", ascending=False).drop_duplicates(subset = ['PERMIT_CD', 'SUBMITTED_DT', 'MPED_DT', 'FEATURE_TXT', 'DESIGNATOR_TXT'])
        submission_metadata_clean = submission_metadata_clean.rename({ "PERMIT_CD": "npdes_permit_id",
                                                    "SUBMITTED_DT": "value_received_date",
                                                    "MPED_DT": "monitoring_period_end_date",
                                                    "FEATURE_TXT": "perm_feature_nmbr",
                                                    "DESIGNATOR_TXT": "limit_set_designator"}, axis = 1)
        #filter to study period:
        icis_dmr = icis_dmr[(icis_dmr['monitoring_period_end_date'] >= dt.date(2016, 12, 21))&
                (icis_dmr['monitoring_period_end_date'] <= dt.date(2020, 12, 31))]
        submission_metadata_clean = submission_metadata_clean[(submission_metadata_clean['monitoring_period_end_date'] >= dt.date(2016, 12, 21))&
                (submission_metadata_clean['monitoring_period_end_date'] <= dt.date(2020, 12, 31))]

        merged = icis_dmr.merge(submission_metadata_clean,
                                                on = ["npdes_permit_id",
                                                    "value_received_date",
                                                    "monitoring_period_end_date",
                                                    "perm_feature_nmbr",
                                                "limit_set_designator"], how='left')
        merged = merged.drop_duplicates(['npdes_permit_id', 'permit_state',
                            'dmr_submission_id', 'dmr_value_id', 'parameter_id'])
        distinct_dmrs = merged.groupby(col_unique).agg({'parameter_id': 'nunique', 
                                                                    'submission_origin': lambda x: pd.isna(x).all()}).rename({'parameter_id':'n_parameters', 'submission_origin':'no_metadata'}, axis=1).reset_index()
        distinct_dmrs['dmr_year'] = [x.year for x in distinct_dmrs['monitoring_period_end_date']]
        distinct_dmrs['dmr_month'] = [x.month for x in distinct_dmrs['monitoring_period_end_date']]
        distinct_dmrs['dmr_id'] = distinct_dmrs.index
        
        dmrs_by_ym = distinct_dmrs.groupby(['npdes_permit_id', 'dmr_year', 'dmr_month']).agg({'no_metadata':sum, 'dmr_id':'count'}).reset_index()
        dmrs_by_ym['metadata_rate'] = 1 - (dmrs_by_ym['no_metadata']/dmrs_by_ym['dmr_id'])
        dmrs_by_ym['state'] = state
        dmrs_by_ym_permit.append(dmrs_by_ym)
        dmrs_by_ym = dmrs_by_ym.groupby(['dmr_year', 'dmr_month']).agg({'dmr_id': sum, 'metadata_rate': 'mean'}).rename({'dmr_id':'n_dmrs'}, axis=1).reset_index()
        dmrs_by_ym['state'] = state
        dmrs_by_ym_state.append(dmrs_by_ym)
    dmrs_by_ym_permit = pd.concat(dmrs_by_ym_permit, ignore_index=True)
    dmrs_by_ym_state = pd.concat(dmrs_by_ym_state, ignore_index=True)

    #apply first party assumptions
    first_party_permits = pd.read_csv(os.path.join(config['output_directory'], 'first_party_permits.csv'))
    dmrs_by_ym_permit['first_party_permit'] = dmrs_by_ym_permit['npdes_permit_id'].isin(first_party_permits['PERMIT_CD'])
    dmrs_by_ym_permit['1p_no_metadata'] = (dmrs_by_ym_permit['first_party_permit'])*dmrs_by_ym_permit['no_metadata']
    dmrs_by_ym_permit['1p_no_metadata_rate'] = dmrs_by_ym_permit['1p_no_metadata']/dmrs_by_ym_permit['dmr_id']
    dmrs_by_ym_permit['1p_or_metadata'] = (dmrs_by_ym_permit['1p_no_metadata']+(dmrs_by_ym_permit['dmr_id'] - dmrs_by_ym_permit['no_metadata']))
    dmrs_by_ym_permit['1p_or_metadata_rate'] = (dmrs_by_ym_permit['1p_no_metadata']+(dmrs_by_ym_permit['dmr_id'] - dmrs_by_ym_permit['no_metadata']))/dmrs_by_ym_permit['dmr_id']
    
    dmrs_by_ym_permit = dmrs_by_ym_permit[~(dmrs_by_ym_permit['npdes_permit_id'].str.contains('KYGW4') | dmrs_by_ym_permit['npdes_permit_id'].str.contains('KYGE4'))]
    permit_no_metadata_pct = dmrs_by_ym_permit.groupby('npdes_permit_id').apply(lambda x: x['1p_or_metadata'].sum()/x['dmr_id'].sum()).reset_index()
    pct_permits_fully_covered = (permit_no_metadata_pct[0] == 0).sum()/permit_no_metadata_pct.shape[0]
    pct_permits_fully_uncovered = (permit_no_metadata_pct[0] ==1).sum()/permit_no_metadata_pct.shape[0]
    pct_permits_partially_covered = ((permit_no_metadata_pct[0] != 0) & (permit_no_metadata_pct[0] != 1)).sum()/permit_no_metadata_pct.shape[0]
    
    #state-wise statistics:
    dmrs_by_state = dmrs_by_ym_permit.groupby('state').agg({'dmr_id': 'sum', '1p_or_metadata':'sum', 'no_metadata': 'sum'}).rename({'dmr_id':'n_dmrs'}, axis=1).reset_index()
    dmrs_by_state['1p_or_metadata_rate'] = dmrs_by_state['1p_or_metadata']/dmrs_by_state['n_dmrs']
    dmrs_by_state['metadata_rate'] = (dmrs_by_state['n_dmrs'] - dmrs_by_state['no_metadata'])/dmrs_by_state['n_dmrs']
    dmrs_by_state.sort_values('1p_or_metadata_rate', ascending=True)[['state', 'n_dmrs', 'metadata_rate', '1p_or_metadata_rate']].round(3).to_latex(os.path.join(config['output_directory'],'summary_statistics',
                                                                                                                                                                'metadata_coverage_by_state.tex'),
                                                                                                                                                                index=False)

    #permits with no metadata reasons:
    no_metadata_permits = permit_no_metadata_pct[permit_no_metadata_pct[0] == 0]['npdes_permit_id']
    users_df = pd.concat([pd.read_excel(os.path.join(shared_data_dir, 'EPA_netdmr_metadata', 'users', x), engine='openpyxl') for x in os.listdir(os.path.join(shared_data_dir, 'EPA_netdmr_metadata', 'users'))])
    #a big proportion have no active users:
    pct_of_no_meta_wout_users = (~no_metadata_permits.isin(users_df['PERMIT_CD'])).sum()/no_metadata_permits.shape[0]

    with open(os.path.join(config['output_directory'], 'summary_statistics', 'metadata_coverage_stats.txt'), 'w') as f:
        f.write(f'Total dmrs: {dmrs_by_state["n_dmrs"].sum():,}\n')
        f.write(f'Pct. with Metadata: {(dmrs_by_state["n_dmrs"].sum() - dmrs_by_state["no_metadata"].sum())/dmrs_by_state["n_dmrs"].sum()}\n')
        f.write(f'Pct. with metadata or first-party: {dmrs_by_state["1p_or_metadata"].sum()/dmrs_by_state["n_dmrs"].sum()}\n')
        f.write(f'Pct. of permits w/ 0% of dmrs covered: {pct_permits_fully_uncovered}')
        f.write(f'Pct. of permits w/ 100% of dmrs covered: {pct_permits_fully_covered}')
        f.write(f'Pct. of permits w/ partial coverage: {pct_permits_partially_covered}')
        f.write(f'Pct. of uncovered permits w/ no active users: {pct_of_no_meta_wout_users}')


    #determine what percent of DMRs per month have metadata:
    def f(x):
        n_dmrs = sum(x['dmr_id'])
        pct_w_metadata = sum(x['1p_no_metadata']+(x['dmr_id'] - x['no_metadata']))/n_dmrs
        return pd.Series([n_dmrs, pct_w_metadata], index=["n_dmrs", "pct_w_metadata"])
    dmrs_by_ym = dmrs_by_ym_permit.groupby(['dmr_year', 'dmr_month']).apply(lambda x: f(x)).reset_index()
    dmrs_by_ym['dmr_date'] = pd.to_datetime(dmrs_by_ym.dmr_year.astype(str) + dmrs_by_ym.dmr_month.astype(str), format='%Y%m')

    #plot 3month running average
    ax1 = dmrs_by_ym.set_index('dmr_date').resample('3M').mean().reset_index().plot(x='dmr_date', y='pct_w_metadata',
                         ylabel='Proportion of DMRs with Metadata', xlabel='DMR date' ,legend=False)
    plt.savefig(os.path.join(config['output_directory'], 'summary_statistics', 'metadata_coverage_timeseries.png'))

    

if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('config_file', default=None)
    args = parser.parse_args()

    with open(args.config_file, 'r') as file:
        config = yaml.safe_load(file)
    main(config)  
