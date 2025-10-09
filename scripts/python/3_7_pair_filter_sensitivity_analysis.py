"""
This file calculates the duplication rates, mean sim score and lab effect for different .
"""


from datetime import datetime
import os
import numpy as np
import pandas as pd
import sys

from tqdm import tqdm
from argparse import ArgumentParser
from sqlalchemy.types import NUMERIC, TEXT
from scipy.stats import chi2_contingency

from pathlib import Path
import yaml
sys.path.insert(0, "../scripts")
from utils import *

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
def get_dupe_rate(df, entity, group,thres):
    dup_rate = df[df['group'] == group].groupby(entity)['similarity'].agg([('n_samples',"count"),('n_dups',n_dups_cal)]).reset_index()   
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
    G3_COMBS = 'group3_'+configs['group_combs_name']
    G4_COMBS = 'group4_'+configs['group_combs_name']
    G5_COMBS = 'group5_'+configs['group_combs_name']
    global combs_dict
    combs_dict = {'group1':G1_COMBS,'group2':G2_COMBS,'group3':G3_COMBS,'group4':G4_COMBS,'group5':G5_COMBS}

    # these results tables must exist on the Postgres server
    G1_RESULTS = 'group1_'+configs['group_results_name']
    G2_RESULTS = 'group2_'+configs['group_results_name']
    G3_RESULTS = 'group3_'+configs['group_results_name']
    G4_RESULTS = 'group4_'+configs['group_results_name']
    G5_RESULTS = 'group5_'+configs['group_results_name']
    global results_dict 
    results_dict = {'group1':G1_RESULTS,'group2':G2_RESULTS,'group3':G3_RESULTS,'group4':G4_RESULTS,'group5':G5_RESULTS}

    # these results tables must exist on the Postgres server
    G1_mped_diff = 'group1_'+configs['group_mped_diff']
    G2_mped_diff = 'group2_'+configs['group_mped_diff']
    G3_mped_diff = 'group3_'+configs['group_mped_diff']
    G4_mped_diff = 'group4_'+configs['group_mped_diff']
    G5_mped_diff = 'group5_'+configs['group_mped_diff']
    global mped_diff_dict 
    mped_diff_dict = {'group1':G1_mped_diff,'group2':G2_mped_diff,'group3':G3_mped_diff,
                    'group4':G4_mped_diff,'group5':G5_mped_diff}
    
    global thres 
    thres = configs['similarity_threshold']
    
    global num_unique
    num_unique = configs['num_unique']
    
    global gini
    gini = configs['gini']
    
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
  
    global uncertain_permits_file
    uncertain_permits_file = os.path.join(configs['output_directory'],configs['uncertain_permits_file'])
    return configs

def load_data(config, n_shared_params, prop_shared_params):
    #make a postgres+pyscopg2 engine
    engine, lcr_tunnel = db_connect(config)
    pair_dfs = []
    dupe_rates_df = []
    uncertain_permits = pd.read_csv(uncertain_permits_file)
    #STATES = ["AK"]
    g1_total_sim = 0
    g1_total_pairs = 0
    g2_total_sim = 0
    g2_total_pairs = 0
    for state in STATES:
        #DO FIRST GROUP
        if consecutive_periods:
            sql = """ 
                WITH
                    g2_permits AS (
                    select distinct npdes_permit_id 
                    from {7})
                SELECT g.similarity, g.npdes_permit_id, g.lab_name FROM {0} g
                    LEFT JOIN {1} USING(combid) 
                    LEFT JOIN {2} USING(rowid)
                    LEFT JOIN {3} USING(similar_rowid)
                    LEFT JOIN g2_permits g2 on g.npdes_permit_id = g2.npdes_permit_id
                    WHERE 
                    g.permit_state = '{4}' and 
                    n_shared_params >= {5} and
                    prop_params_shared >= {6} and
                    (same_period = 1 or one_period = 1) and
                    n_value_params >= {5} and
                    similar_n_value_params >= {5} and
                    g2.npdes_permit_id is null
                """.format(results_dict['group1'], mped_diff_dict['group1'],  
                           DMR_MATRIX_NAME, 'similar_'+DMR_MATRIX_NAME,
                           state, n_shared_params, prop_shared_params,
                           results_dict['group2'])
        else:
            sql = """
                WITH
                    g2_permits AS (
                    select distinct npdes_permit_id 
                    from {4})
                SELECT g.similarity, g.npdes_permit_id, g.lab_name FROM {0} g
                    LEFT JOIN {2} USING(rowid)
                    LEFT JOIN {3} USING(similar_rowid)
                    LEFT JOIN g1_permits g2 g2 on g.npdes_permit_id = g2.npdes_permit_id
            WHERE g.permit_state = '{1}' and
            n_shared_params >= {2} and
            prop_params_shared >= {3} and
            g2.npdes_permit_id is null""".format(results_dict['group1'],
                                                  DMR_MATRIX_NAME, 'similar_'+DMR_MATRIX_NAME,
                                                  state, n_shared_params, prop_shared_params)
        df = pd.read_sql(sql, con=engine)
        df = df[(~df['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))]

        df['state'] = state
        df['group'] = 'Same permit'
        dup_rate = get_dupe_rate(df, 'npdes_permit_id', 'Same permit',thres)
        dupe_rates_df.append(dup_rate)
        g1_total_sim+= df['similarity'].sum()
        g1_total_pairs += df.shape[0]
        #DO SECOND GROUP
        if consecutive_periods:
            sql = """
                    WITH
                    g1_permits AS (
                    select distinct npdes_permit_id 
                    from {7})
                    SELECT g.similarity, g.npdes_permit_id, g.lab_name FROM {0} g
                    LEFT JOIN {1} USING(combid)
                    LEFT JOIN {2} USING(rowid)
                    LEFT JOIN {3} USING(similar_rowid)
                    LEFT JOIN g1_permits g1 on g.npdes_permit_id = g1.npdes_permit_id

                    WHERE 
                    g.permit_state = '{4}' and 
                    n_shared_params >= {5} and
                    prop_params_shared >= {6} and
                    (same_period = 1 or one_period = 1) and
                    n_value_params >= {5} and
                    similar_n_value_params >= {5} and
                    g1.npdes_permit_id is null
                """.format(results_dict['group2'], mped_diff_dict['group2'], 
                           DMR_MATRIX_NAME, 'similar_'+DMR_MATRIX_NAME,
                           state, n_shared_params, prop_shared_params,
                           results_dict['group1'])
        else:
            sql = """
            WITH
                g1_permits AS (
                select distinct npdes_permit_id 
                from {4})
            SELECT g.similarity, g.npdes_permit_id, g.lab_name FROM {0} g
             LEFT JOIN {1} USING(rowid)
             LEFT JOIN {2} USING(similar_rowid)
             LEFT JOIN g1_permits g1 on g.npdes_permit_id = g1.npdes_permit_id
              WHERE permit_state = '{3}' and
                n_shared_params >= {4} and
                  prop_params_shared >= {5}
                  and
                    n_value_params >= {4} and
                    similar_n_value_params >= {4} and
                    g1.npdes_permit_id is null""".format(results_dict['group2'],  
                           DMR_MATRIX_NAME, 'similar_'+DMR_MATRIX_NAME,
                           state, n_shared_params, prop_shared_params, results_dict['group1'])        
        df = pd.read_sql(sql, con=engine)
        df = df[(~df['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))]

        df['group'] = 'Same lab same permit'
        df['state'] = state
        dup_rate = get_dupe_rate(df, ['lab_name', 'npdes_permit_id'], 'Same lab same permit',thres)
        dupe_rates_df.append(dup_rate)
        g2_total_sim+= df['similarity'].sum()
        g2_total_pairs += df.shape[0]
    dupe_rates_df = pd.concat(dupe_rates_df, ignore_index=True)

    engine.dispose()
    if not lcr_tunnel is None:
        lcr_tunnel.close()
    return  g1_total_sim/g1_total_pairs, g2_total_sim/g2_total_pairs, dupe_rates_df

def generate_stats(config):
    rows = []
    for n_params in tqdm([10, 9, 8, 7, 6, 5, 4, 3]):
        for pct_params in [0.2, 0.4, 0.6, 0.8, 1.0]:
            g1_mean_sim_score, g2_mean_sim_score, dupe_rates_df = load_data(config, n_shared_params=n_params, prop_shared_params=pct_params)
            #For each unique group in dupe rates file
            df_filtered = dupe_rates_df[dupe_rates_df['group']=='Same permit']
            g1_duplicates= df_filtered['n_dups'].sum()
            g1_samples =df_filtered['n_samples'].sum()
            g1_rate = g1_duplicates/g1_samples * 1000
            g1_permits = df_filtered['npdes_permit_id'].nunique()
            g1_permits_w_duplicates = df_filtered[df_filtered['n_dups'] > 0]['npdes_permit_id'].nunique()
            g1_permit_pct = g1_permits_w_duplicates/g1_permits * 1000
            df_filtered = dupe_rates_df[dupe_rates_df['group']=='Same lab same permit']
            g2_duplicates= df_filtered['n_dups'].sum()
            g2_samples =df_filtered['n_samples'].sum()
            g2_rate = g2_duplicates/g2_samples * 1000
            g2_permits = df_filtered['npdes_permit_id'].nunique()
            g2_permits_w_duplicates = df_filtered[df_filtered['n_dups'] > 0]['npdes_permit_id'].nunique()
            g2_permit_pct = g2_permits_w_duplicates/g2_permits * 1000

            lab_effect_dupe_rate= g2_rate - g1_rate
            lab_effect_dupe_rate_pct = lab_effect_dupe_rate/g1_rate
            lab_effect_permit_pct= g2_permit_pct - g1_permit_pct
            lab_effect_permit_pct_pct = lab_effect_permit_pct/g1_permit_pct
            lab_effect_mean_sim= g2_mean_sim_score- g1_mean_sim_score
            p_value_dupe_rate= chi2_contingency([[g2_duplicates, g1_duplicates],
                                                 [g2_samples, g1_samples]])[1]
            p_value_permit_pct= chi2_contingency([[g2_permits_w_duplicates, g1_permits_w_duplicates],
                                                  [g2_permits, g1_permits]])[1]

            rows.append([n_params, pct_params, 
                               g1_mean_sim_score,g1_duplicates,g1_samples,g1_rate,g1_permits,g1_permits_w_duplicates, g1_permit_pct,
                               g2_mean_sim_score,g2_duplicates,g2_samples,g2_rate,g2_permits,g2_permits_w_duplicates, g2_permit_pct,
                               lab_effect_dupe_rate, lab_effect_dupe_rate_pct, lab_effect_permit_pct, lab_effect_permit_pct_pct, lab_effect_mean_sim, p_value_dupe_rate, p_value_permit_pct])
    df = pd.DataFrame(rows, columns=['n_shared_params', 'pct_shared_params', 
                               'g1_mean_sim_score','g1_duplicates','g1_samples','g1_rate','g1_permits','g1_permits_w_duplicates', 'g1_permit_pct',
                               'g2_mean_sim_score','g2_duplicates','g2_samples','g2_rate','g2_permits','g2_permits_w_duplicates','g2_permit_pct',
                               'lab_effect_dupe_rate', 'lab_effect_dupe_rate_pct', 'lab_effect_permit_pct', 'lab_effect_permit_pct_pct', 'lab_effect_mean_sim', 
                               'p_value_dupe_rate', 'p_value_permit_pct'])

    return df

if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('config_file', default=None)
    args = parser.parse_args()
    config = parse_config(args.config_file)
    print(DMR_MATRIX_NAME)

    #df = generate_stats(config)
    #df.to_csv(os.path.join(OUT,"pair_filter_sensitivity.csv"),index=False)
    df = pd.read_csv(os.path.join(OUT,"pair_filter_sensitivity.csv"))
    import seaborn as sns
    fig, ax= plt.subplots()
    df['lab_effect_dupe_rate_sig'] = [str(x['lab_effect_dupe_rate'])+'***' if x['p_value_dupe_rate'] <=0.01 else str(x['lab_effect_dupe_rate']) for i, x in df.iterrows()]
    df.pivot(index='n_shared_params', columns ='pct_shared_params', values = 'lab_effect_dupe_rate_sig').to_csv(os.path.join(OUT, 'lab_duperate_effect_sig_pair_filters_sensitivty.csv'))
    sns.heatmap(df.pivot(index='n_shared_params', columns ='pct_shared_params', values = 'lab_effect_dupe_rate'),
            annot=True, fmt=".3f", cmap="crest", ax=ax)
    ax.set_ylabel('Minimum number of parameters shared between DMRs')
    ax.set_xlabel('Minimum proportion of parameters shared between DRMs')
    fig.savefig(os.path.join(OUT, 'lab_duperate_effect_pair_filters_sensitivity.pdf'))
    
    fig, ax= plt.subplots()
    df['lab_effect_dupe_rate_pct_sig'] = [str(x['lab_effect_dupe_rate_pct'])+'***' if x['p_value_dupe_rate'] <=0.01 else str(x['lab_effect_dupe_rate_pct']) for i, x in df.iterrows()]
    df.pivot(index='n_shared_params', columns ='pct_shared_params', values = 'lab_effect_dupe_rate_pct_sig').to_csv(os.path.join(OUT, 'lab_duperate_effect_pct_sig_pair_filters_sensitivty.csv'))
    sns.heatmap(df.pivot(index='n_shared_params', columns ='pct_shared_params', values = 'lab_effect_dupe_rate_pct'),
            annot=True, fmt=".3f", cmap="crest", ax=ax)
    ax.set_ylabel('Minimum number of parameters shared between DMRs')
    ax.set_xlabel('Minimum proportion of parameters shared between DRMs')
    fig.savefig(os.path.join(OUT, 'lab_duperate_effect_pct_pair_filters_sensitivity.pdf'))

    fig, ax= plt.subplots()
    df['lab_effect_permit_pct_sig'] = [str(x['lab_effect_permit_pct'])+'***' if x['p_value_permit_pct'] <=0.01 else str(x['lab_effect_permit_pct']) for i, x in df.iterrows()]
    df.pivot(index='n_shared_params', columns ='pct_shared_params', values = 'lab_effect_permit_pct_sig').to_csv(os.path.join(OUT, 'lab_permit_pct_effect_sig_pair_filters_sensitivty.csv'))
    sns.heatmap(df.pivot(index='n_shared_params', columns ='pct_shared_params', values = 'lab_effect_permit_pct'),
                annot=True, fmt=".3f", cmap="crest", ax=ax)
    ax.set_ylabel('Minimum number of parameters shared between DMRs')
    ax.set_xlabel('Minimum proportion of parameters shared between DRMs')
    fig.savefig(os.path.join(OUT, 'lab_permit_pct_effect_pair_filters_sensitivity.pdf'))

    fig, ax= plt.subplots()
    df['lab_effect_permit_pct_pct_sig'] = [str(x['lab_effect_permit_pct'])+'***' if x['p_value_permit_pct'] <=0.01 else str(x['lab_effect_permit_pct']) for i, x in df.iterrows()]
    df.pivot(index='n_shared_params', columns ='pct_shared_params', values = 'lab_effect_permit_pct_pct_sig').to_csv(os.path.join(OUT, 'lab_permit_pct_pct_effect_sig_pair_filters_sensitivty.csv'))
    sns.heatmap(df.pivot(index='n_shared_params', columns ='pct_shared_params', values = 'lab_effect_permit_pct_pct'),
                annot=True, fmt=".3f", cmap="crest", ax=ax)
    ax.set_ylabel('Minimum number of parameters shared between DMRs')
    ax.set_xlabel('Minimum proportion of parameters shared between DRMs')
    fig.savefig(os.path.join(OUT, 'lab_permit_pct_pct_effect_pair_filters_sensitivity.pdf'))

    fig, ax = plt.subplots(1,2, sharex=True, sharey=True, figsize=(9,6))
    cbar_ax = fig.add_axes([0.92, .3, .02, .4])
    plt.subplots_adjust(right=0.9)
    sns.heatmap(df.pivot(index='n_shared_params', columns ='pct_shared_params', values = 'lab_effect_dupe_rate_pct'),
            annot=True, fmt=".3f", cmap="crest",
            ax=ax[0], cbar = False,
            vmin=df[['lab_effect_dupe_rate_pct', 'lab_effect_permit_pct_pct']].min(axis=None).round(1)-0.05,
            vmax= df[['lab_effect_dupe_rate_pct', 'lab_effect_permit_pct_pct']].max(axis=None).round(1)+0.05,)
    ax[0].xaxis.label.set_visible(False)
    ax[0].yaxis.label.set_visible(False)

    sns.heatmap(df.pivot(index='n_shared_params', columns ='pct_shared_params', values = 'lab_effect_permit_pct_pct'),
            annot=True, fmt=".3f", cmap="crest", 
            ax=ax[1], cbar = True, 
            vmin=df[['lab_effect_dupe_rate_pct', 'lab_effect_permit_pct_pct']].min(axis=None).round(1)-0.05,
            vmax= df[['lab_effect_dupe_rate_pct', 'lab_effect_permit_pct_pct']].max(axis=None).round(1)+0.05,\
            cbar_ax = cbar_ax
            )
    ax[1].xaxis.label.set_visible(False)
    ax[1].yaxis.label.set_visible(False)
    fig.supxlabel('Minimum proportion of parameters shared between DRMs')
    fig.supylabel('Minimum number of parameters shared between DMRs')
    #plt.tight_layout()
    fig.savefig(os.path.join(OUT, 'combined_pct_effect_pair_filters_sensitivity.pdf'))

    fig, ax = plt.subplots(1, 2, sharey=True, figsize= (8, 4))
    sns.lineplot(df[df['pct_shared_params'] == 0.6], x='n_shared_params', y='g1_mean_sim_score', ax=ax[0], label='First-party', legend=False)
    sns.lineplot(df[df['pct_shared_params'] == 0.6], x='n_shared_params', y='g2_mean_sim_score', ax=ax[0], label='Third-party', legend=False)
    ax[0].set_xlabel('Minimum number of parameters\n shared between DMRs')
    ax[0].set_ylabel('Mean Similarity Score')
    sns.lineplot(df[df['n_shared_params'] == 5], x='pct_shared_params', y='g1_mean_sim_score', ax=ax[1], label='First-party', legend=False)
    sns.lineplot(df[df['n_shared_params'] == 5], x='pct_shared_params', y='g2_mean_sim_score', ax=ax[1], label='Third-party', legend=False)
    ax[1].set_xlabel('Minimum proportion of parameters\n shared between DMRs')
    ax[1].yaxis.label.set_visible(False)
    handles, labels = ax[1].get_legend_handles_labels()
    fig.legend(handles, labels, loc='center right',  bbox_to_anchor=(1.17, 0.5))
    plt.tight_layout()
    fig.savefig(os.path.join(OUT,'similarity_score_sensitivity.pdf'), bbox_inches='tight')

    fig, ax = plt.subplots(1, 2, sharey=True, figsize= (8, 4))
    sns.lineplot(df[df['pct_shared_params'] == 0.6], x='n_shared_params', y='g1_permit_pct', ax=ax[0], label='First-party', legend=False)
    sns.lineplot(df[df['pct_shared_params'] == 0.6], x='n_shared_params', y='g2_permit_pct', ax=ax[0], label='Third-party', legend=False)
    ax[0].set_xlabel('Minimum number of parameters\n shared between DMRs')
    ax[0].set_ylabel('Rate of permits with duplicates (per thousand)')
    sns.lineplot(df[df['n_shared_params'] == 5], x='pct_shared_params', y='g1_permit_pct', ax=ax[1], label='First-party', legend=False)
    sns.lineplot(df[df['n_shared_params'] == 5], x='pct_shared_params', y='g2_permit_pct', ax=ax[1], label='Third-party', legend=False)
    ax[1].set_xlabel('Minimum proportion of parameters\n shared between DMRs')
    ax[1].yaxis.label.set_visible(False)
    handles, labels = ax[1].get_legend_handles_labels()
    fig.legend(handles, labels, loc='center right',  bbox_to_anchor=(1.17, 0.5))
    plt.tight_layout()
    fig.savefig(os.path.join(OUT, 'permit_rate_sensitivity.pdf'), bbox_inches='tight')

    fig, ax = plt.subplots(1, 2, sharey=True, figsize= (8, 4))
    sns.lineplot(df[df['pct_shared_params'] == 0.6], x='n_shared_params', y='g1_rate', ax=ax[0], label='First-party', legend=False)
    sns.lineplot(df[df['pct_shared_params'] == 0.6], x='n_shared_params', y='g2_rate', ax=ax[0], label='Third-party', legend=False)
    ax[0].set_xlabel('Minimum number of parameters\n shared between DMRs')
    ax[0].set_ylabel('Duplication rate (per thousand)')
    sns.lineplot(df[df['n_shared_params'] == 5], x='pct_shared_params', y='g1_rate', ax=ax[1], label='First-party', legend=False)
    sns.lineplot(df[df['n_shared_params'] == 5], x='pct_shared_params', y='g2_rate', ax=ax[1], label='Third-party', legend=False)
    ax[1].set_xlabel('Minimum proportion of parameters\n shared between DMRs')
    ax[1].yaxis.label.set_visible(False)
    handles, labels = ax[1].get_legend_handles_labels()
    fig.legend(handles, labels, loc='center right',  bbox_to_anchor=(1.17, 0.5))
    plt.tight_layout()
    fig.savefig(os.path.join(OUT, 'duplication_rate_sensitivity.pdf'), bbox_inches='tight')