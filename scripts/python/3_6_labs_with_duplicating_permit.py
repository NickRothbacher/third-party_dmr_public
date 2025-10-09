import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import os
import seaborn as sns
from scipy.stats import binom
import nest_asyncio
import yaml, string
import ohio.ext.pandas
import sshtunnel
from pathlib import Path
from sqlalchemy import create_engine
from argparse import ArgumentParser

from utils import db_connect 

def main(configs):
    gini = configs['gini']
    num_unique = configs['num_unique']
    thres = configs['similarity_threshold']
    pair_sample_rate = configs['pair_sample_rate']
    consecutive_periods = configs['consecutive_periods']
    remove_internal_features = configs['remove_internal_features']
    dmr_matrix = configs['dmr_table_name']
    out_95 = os.path.join(configs['output_directory'],f'results_gini_{gini}_unique_{num_unique}_similarity_0.95_pair_samplerate{pair_sample_rate}_cons_periods_{consecutive_periods}_remove_internal_{remove_internal_features}')
    engine, lcr_tunnel = db_connect(configs)
    lab_permit_count = pd.read_sql(f"""
        select d.lab_name, count(distinct d.npdes_permit_id) as total_permits
        from {dmr_matrix} d
        left join uncertain_permits_filter_fix2 up using(npdes_permit_id)
        where lab_name is not Null
        and up.npdes_permit_id is Null
        group by lab_name
        """, con=engine)
    
    similarities_95 = pd.read_csv(os.path.join(out_95, 'dupe_rates.csv'))
    
    # within-permit duplication statistics:
    g2 = similarities_95[similarities_95['group'] == 'Same lab same permit']

    n_permits_w_dupes = g2.groupby(['lab_name']).agg({"n_dups": lambda x: sum(x > 0), 
                                                  'npdes_permit_id':lambda x: x.nunique()}).reset_index()\
                                            .rename({'npdes_permit_id':'valid_permits'}, axis=1).sort_values('n_dups', ascending=False)\
                                            .merge(lab_permit_count, on='lab_name')
    n_permits_w_dupes['pct_dups'] = n_permits_w_dupes['n_dups']/n_permits_w_dupes['total_permits']
    n_permits_w_dupes['pct_of_dups'] = n_permits_w_dupes['n_dups']/n_permits_w_dupes['n_dups'].sum()
    total_prevalence = n_permits_w_dupes['n_dups'].sum()/n_permits_w_dupes['valid_permits'].sum()
    n_permits_w_dupes['expected_dups'] = (total_prevalence*n_permits_w_dupes['valid_permits']).round(3)
    n_permits_w_dupes['diff_expected'] = n_permits_w_dupes['n_dups'] - n_permits_w_dupes['expected_dups']
    n_permits_w_dupes['pct_diff_expected'] = n_permits_w_dupes['diff_expected']/n_permits_w_dupes['expected_dups'] *100
    #save unedited stats for posterity
    n_permits_w_dupes.to_csv(os.path.join(out_95,'all_labs_same_permit_duplicate_count.csv'), index=False)
    
    #anonymize the lab names:
    letters = list(string.ascii_uppercase)
    out_df = n_permits_w_dupes[n_permits_w_dupes['n_dups'] >1].sort_values('diff_expected', ascending=False)
    out_df['anon_lab_names'] = [letters[i] for i in range(out_df.shape[0])]
    anon_lab_key = {x['lab_name']: x['anon_lab_names'] for i, x in out_df.iterrows()}
    out_df[['anon_lab_names', 'total_permits', 'n_dups','expected_dups', 'diff_expected']].sort_values('diff_expected', ascending=False).round(1).to_latex(os.path.join(out_95, 'top_g2_labs.tex'), index=False)
    
    with open(os.path.join(out_95, 'same_permit_lab_duplicate_count_stats.txt'), 'w') as f:
        f.write(f"Total permits submitting with labs: {n_permits_w_dupes['total_permits'].sum()}. Permits with valid pairs for duplicates {n_permits_w_dupes['valid_permits'].sum()}")
        f.write(f"Percent of valid permits with lab duplicates: {total_prevalence:.3f}")
        f.write(f"Percent of labs with any permits that duplicate: {sum(n_permits_w_dupes['n_dups'] > 0)/len(n_permits_w_dupes) *100:.3f}%\n")
        f.write(f"Total number of permits w/ lab duplicate: {n_permits_w_dupes['n_dups'].sum()}\n")
        f.write(f"Labs with 2 or more duplicating permits: {sum(n_permits_w_dupes['n_dups'] > 1)} ({sum(n_permits_w_dupes['n_dups'] > 1)/len(n_permits_w_dupes) *100:.3f} %)\n")
        f.write(f"Permits w/ duplicates on multiple duplicating permit labs: {n_permits_w_dupes[n_permits_w_dupes['n_dups'] > 1]['n_dups'].sum()} ({n_permits_w_dupes[n_permits_w_dupes['n_dups'] > 1]['n_dups'].sum()/n_permits_w_dupes['n_dups'].sum() *100:.3f}%)\n")
       
    #between-permit duplication statistics:
    g3_similarities_95 = pd.read_csv(os.path.join(out_95, 'dupe_rates.csv'))
    g3_similarities_95 = g3_similarities_95[g3_similarities_95['group'] == 'Same lab diff permit']

    all_permits = g3_similarities_95.groupby('lab_name').agg({"n_dups": lambda x: int(sum(x)),
                                                        "npdes_permit_id": lambda x: set(x),
                                                        'similar_npdes_permit_id':lambda x: set(x)}).reset_index()
    all_permits['valid_permits'] = [int(len(x.npdes_permit_id.union(x.similar_npdes_permit_id))) for i, x in all_permits.iterrows()]
    all_permits.drop(['npdes_permit_id', 'similar_npdes_permit_id'], axis=1, inplace=True)
    n_permits_w_dupes_g3 = g3_similarities_95[g3_similarities_95['n_dups'] >0].groupby(['lab_name']).agg({
                                                                     "npdes_permit_id": lambda x: set(x),
                                                                     'similar_npdes_permit_id':lambda x: set(x)}).reset_index()
    n_permits_w_dupes_g3['n_permits_w_duplicates'] = [int(len(x.npdes_permit_id.union(x.similar_npdes_permit_id))) for i, x in n_permits_w_dupes_g3.iterrows()]
    n_permits_w_dupes_g3.drop(['npdes_permit_id', 'similar_npdes_permit_id'], axis=1, inplace=True)
    all_permits = all_permits.merge(n_permits_w_dupes_g3, how='left', on='lab_name').fillna(0)
    p_dupe_g3 = all_permits['n_permits_w_duplicates'].sum()/all_permits['valid_permits'].sum()
    all_permits['expected_w_duplicates'] = all_permits['valid_permits']*p_dupe_g3
    all_permits = all_permits.merge(lab_permit_count, on='lab_name')
    all_permits.to_csv(os.path.join(out_95,'all_labs_different_permit_duplicate_count.csv'))

    #anonymize labs:
    out_df_g3 = all_permits[all_permits['n_permits_w_duplicates'] >2][['lab_name', 'total_permits', 'n_permits_w_duplicates']].round(3).sort_values('n_permits_w_duplicates', ascending=False)

    i = 0
    anon_names = []
    for lab in out_df_g3['lab_name']:
        if lab in anon_lab_key:
            anon_names.append(anon_lab_key[lab])
        else:
            anon_names.append(letters[len(anon_lab_key)+i])
            i+=1
    out_df_g3['anon_lab_names'] = anon_names
    out_df_g3[['anon_lab_names', 'total_permits', 'n_permits_w_duplicates']].to_latex(os.path.join(out_95, 'top_group3_labs.tex'), index=False)

    total_g3_dupes = all_permits['n_permits_w_duplicates'].sum()
    top_g3_dupes = all_permits[all_permits['n_permits_w_duplicates'] >=3]['n_permits_w_duplicates'].sum()
    with open(os.path.join(out_95, 'different_permit_lab_duplicate_count_stats.txt'), 'w') as f:
        f.write(f"Labs with different permit comparisons: {all_permits.shape[0]}\n")
        f.write(f"labs with different permit duplicates: {all_permits[all_permits['n_dups'] > 0].shape[0]} ({all_permits[all_permits['n_dups'] > 0].shape[0]/all_permits.shape[0] *100}%)\n")
        f.write(f"Different permit duplicates: {total_g3_dupes}, different permit duplicates from labs with more than 3 duplicates: {top_g3_dupes} ({top_g3_dupes/total_g3_dupes *100:.3f}% of all duplicates)")
        f.write(f"Percent of labs with any permits that duplicate: {len(set(g3_similarities_95[g3_similarities_95['n_dups'] > 0]['lab_name']))/g3_similarities_95.lab_name.nunique() *100:.3f}%\n")
        f.write(f"Percent of labs with 3 or more permits that duplicate: {sum(n_permits_w_dupes_g3['n_permits_w_duplicates'] > 2)/g3_similarities_95.lab_name.nunique() *100:.3f}%\n")

    if lcr_tunnel is not None:
        lcr_tunnel.close()
    engine.dispose()
if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('config_file', default=None)
    args = parser.parse_args()

    with open(args.config_file, 'r') as f:
        configs = yaml.safe_load(f)
    main(configs)
