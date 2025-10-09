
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
    group_names_dict = {'group1': 'Same permit', 'group2':'Same lab same permit',
                        'group3': 'Same lab diff permit',
                        }
    #make a postgres+pyscopg2 engine
    engine, lcr_tunnel = db_connect(config)
    pair_dfs = []
    dupe_rates_df = []
    palette = ['#1f77b4','#ff7f0e']
    for state in tqdm.tqdm(STATES):
        print(f"STARTING {state}")
        for group in group_names_dict.keys():
            print(group)
            if consecutive_periods:
                sql = """
                        SELECT res.npdes_permit_id, res.similar_npdes_permit_id, res.lab_name,
                        similarity, n_shared_params, max_n_value_params FROM {0} res
                        LEFT JOIN {1} USING(combid)""".format(results_dict[group], mped_diff_dict[group])
                if remove_internal_features:
                    sql = sql+"""
                        left join {0} USING(rowid)
                        left join {1} USING(similar_rowid)
                        WHERE perm_feature_type_code = 'EXO' and
                        similar_perm_feature_type_code = 'EXO' and""".format(DMR_MATRIX_NAME, 'similar_'+DMR_MATRIX_NAME)
                else:
                    sql = sql+""" WHERE """

                sql = sql+""" 
                        res.permit_state = '{0}' and 
                        n_shared_params >= {1} and
                        prop_params_shared >= {2} and
                        (same_period = 1 or one_period = 1)
                    """.format(state, n_shared_params, prop_shared_params)
            else:
                if remove_internal_features:
                    sql = """SELECT * FROM {0} res
                            LEFT JOIN {1} USING(rowid)
                            LEFT JOIN {2} USING(similar_rowid)
                            WHERE res.permit_state = '{3}' and
                            n_shared_params >= {4} and 
                            prop_params_shared >= {5}""".format(results_dict[group], DMR_MATRIX_NAME, 'similar_'+DMR_MATRIX_NAME,
                                                                state, n_shared_params, prop_shared_params)
                else:
                    sql = "SELECT * FROM {0} WHERE permit_state = '{1}' and n_shared_params >= {2} and prop_params_shared >= {3}".format(results_dict[group],state, n_shared_params, prop_shared_params)
            df = pd.read_sql(sql, con=engine)
            df = df[(~df['npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))&(~df['similar_npdes_permit_id'].isin(uncertain_permits['PERMIT_CD']))]
            df['state'] = state
            df['group'] = group_names_dict[group]
            pair_dfs.append(df[['similarity','group','state', 'n_shared_params', 'max_n_value_params']])#.sample(frac=pair_sample_rate))
            if group == 'group1':
                dup_rate = get_dupe_rate(df, 'npdes_permit_id', group_names_dict[group])
            elif group =='group2' or group =='group3':
                dup_rate = get_dupe_rate(df, ['npdes_permit_id', 'similar_npdes_permit_id', 'lab_name'], group_names_dict[group])
            else:
                raise NotImplementedError("Placebo requested")
            dupe_rates_df.append(dup_rate)
            del df

    result_df = pd.concat(pair_dfs, ignore_index=True)
    dupe_rates_df = pd.concat(dupe_rates_df, ignore_index=True)
    if os.path.exists(OUT)==False:
       os.makedirs(OUT)
    dupe_rates_df.to_csv(os.path.join(OUT, f'dupe_rates.csv'), index=False)
    dupe_rates_df.fillna(0, inplace=True)
    print('Plotting figures')
    fig = plt.figure()
    # plot histogram of distribution with entity highlighted       
    sns.kdeplot(dupe_rates_df[dupe_rates_df['group']=='Same permit']['dup_rate'],label='First-party submitted',cut=0)
    sns.kdeplot(dupe_rates_df[dupe_rates_df['group']=='Same lab same permit']['dup_rate'],label='Third-party submitted', cut=0)

    plt.xlim(left=1)
    plt.ylim(top=0.01)
    # add title
    plt.legend()
    plt.title("Near Exact Duplication Rate by Group")
    plt.xlabel("Duplicate Rate in duplicates per thousand")
    plt.ylabel("Density")
    plt.savefig(os.path.join(OUT, f'Duplication_rates_histogram.png'))

    fig = plt.figure()
    # plt.scatter(dupe_rates_df[dupe_rates_df['group']=='Same lab diff permit']['n_samples'],
    #         dupe_rates_df[dupe_rates_df['group']=='Same lab diff permit']['n_dups'],
    #         label='Same lab diff permit')
    plt.scatter(dupe_rates_df[dupe_rates_df['group']=='Same lab same permit']['n_samples'],
            dupe_rates_df[dupe_rates_df['group']=='Same lab same permit']['n_dups'],
            label='Same lab same permit')
    plt.legend()
    plt.title("Number of duplicate DMRs vs number of pairs sampled")
    plt.xlabel("Number of Samples")
    plt.ylabel("Number of duplicates")
    plt.savefig(os.path.join(OUT, f'samples_vs_dupes.png')) 
    
    fig = plt.figure()
    plt.scatter(dupe_rates_df[dupe_rates_df['group']=='Same lab same permit']['dup_rate'],
            dupe_rates_df[dupe_rates_df['group']=='Same lab same permit']['n_dups'],
            label='Same lab same permit')
    plt.legend()
    plt.title("Duplicate DMR rate vs number of pairs sampled")
    plt.xlabel("Number of Samples")
    plt.ylabel("Duplicate rate per thousand")
    plt.savefig(os.path.join(OUT, f'samples_vs_dupe_rate.png'))

    fig = plt.figure()

    if result_df.shape[0] == 0:
        print("No pairs found after filtering. Not creating figures.")
        sys.exit()

    result_df.fillna(0, inplace=True)

# plot histogram of distribution with entity highlighted
    #we don't use the KDE version in the draft anymore
    # x = np.linspace(-0.01, 1.01, num=1024)
    # y = FFTKDE(kernel='gaussian', bw='scott').fit(result_df[result_df['group']=='Same permit'].sample(frac=pair_sample_rate)['similarity'].to_numpy()).evaluate(grid_points=x)
    # sns.lineplot(x=x, y=y,label='First-party submitted')
    # y = FFTKDE(kernel='gaussian', bw='scott').fit(result_df[result_df['group']=='Same lab same permit'].sample(frac=pair_sample_rate)['similarity'].to_numpy()).evaluate(grid_points=x)
    # sns.lineplot(x=x, y=y,label='Third-party submitted')
    # plt.xlim(left=0.001)
    # # add title
    # plt.legend(title='Submitter')
    # plt.title("Similarity Score by Submitter Type")
    # plt.xlabel("Similarity")
    # plt.ylabel("Density")

    # plt.savefig(os.path.join(OUT, f'Similarity_score_kde.png'))
    # plt.savefig(os.path.join(OUT,"figure5_kde.pdf"), format="pdf", bbox_inches="tight")
    # #Maybe add the count of the total pairs which are above the threshold for each group
    # plt.xlim(0.85, 1)
    # plt.ylim(0, 0.1)
    # plt.savefig(os.path.join(OUT, f'Similarity_score_kde_zoomed.png'))
    # plt.savefig(os.path.join(OUT,"figure6_kde.pdf"), format="pdf", bbox_inches="tight")

    rdf = result_df.fillna(0)
    rdf['Submitter'] = rdf['group'].map({'Same permit':'First-party submitted',
                                        'Same lab same permit':'Third-party submitted'})
    fig, ax = plt.subplots()
    sns.histplot(rdf, x='similarity', 
                    stat="proportion", common_norm=False, element="step", fill = False,
                        bins=100, hue='Submitter', ax = ax,
                         palette = palette)
    ax.set(xlabel = "Similarity", ylabel="Proportion of Pairs")
    #p.set_x_label("Similarity")
    #p.set_y_label("DMR Pairs")
    #fig.suptitle("Similarity Score by Submitter Type")
    fig.savefig(os.path.join(OUT, f'Similarity_score_hist.png'))
    fig.savefig(os.path.join(OUT, f'figure5_hist.pdf'), format="pdf", bbox_inches="tight")


    rdf = result_df.fillna(0)
    rdf['weight'] =  rdf.groupby('group')['group'].transform(lambda g: 1 / len(g))
    rdf = rdf[rdf['similarity'] >= 0.85]
    rdf['Submitter'] = rdf['group'].map({'Same permit':'First-party submitted',
                                        'Same lab same permit':'Third-party submitted'})
    fig, ax = plt.subplots()
    sns.histplot(rdf, x='similarity', 
                 weights='weight', #weight down the samples to make proportions equal to the total not the subset
                    stat="count", #sum will make the total of each bin equal to the top level proportion
                    common_norm=False,
                        bins=25, hue='Submitter',
                         element="step", fill = False, ax=ax,
                         palette = palette)
    ax.set(xlabel = "Similarity", ylabel="Proportion of Pairs")
    fig.savefig(os.path.join(OUT, f'Similarity_score_hist_zoomed.png'))
    fig.savefig(os.path.join(OUT, f'figure6_hist.pdf'), format="pdf", bbox_inches="tight")

#these figures aren't used in the draft anymore:
#     fig = plt.figure()

#     result_df.fillna(0, inplace=True)
#     result_df_clipped = result_df.copy()
#     result_df_clipped['n_shared_params'] = result_df_clipped['n_shared_params'].clip(5, 20)
#     #x = np.linspace(4, 21, num=8)
# # plot histogram of number of shared parameters for the pairs
#     sns.histplot(data= result_df_clipped, x='n_shared_params',hue='group',
#                     stat="density", common_norm=False,
#                     bins =8, element="step", fill=False)
#     # add title
#     plt.title("Number of Shared Parameters in Pairs by Group")
#     plt.xlabel("N Shared Parameters")
#     plt.ylabel("Density")

#     plt.savefig(os.path.join(OUT, f'N_shared_params_histogram.png')) 
    
    #not used in 
#     result_df['prop_shared_parameters'] = result_df['n_shared_params']/result_df['max_n_value_params']
# # plot histogram of number of shared parameters for the pairs
#     x = np.linspace(-0.01, 1.01, num=50)
#     y = FFTKDE(kernel='gaussian', bw='scott').fit(result_df[result_df['group']=='Same permit'].sample(frac=pair_sample_rate)['prop_shared_parameters'].to_numpy()).evaluate(grid_points=x)
#     sns.lineplot(x=x, y=y,label='Same Permit')
#     y = FFTKDE(kernel='gaussian', bw='scott').fit(result_df[result_df['group']=='Same lab same permit'].sample(frac=pair_sample_rate)['prop_shared_parameters'].to_numpy()).evaluate(grid_points=x)
#     sns.lineplot(x=x, y=y,label='Same lab same permit')
#     plt.xlim(left=0.001)
#     # add title
#     plt.legend()
#     plt.title("Minimum Proportion of Shared Parameters in Pairs by Group")
#     plt.xlabel("Fraction Shared Parameters")
#     plt.ylabel("Density")

#     plt.savefig(os.path.join(OUT, f'P_shared_params_histogram.png'))


    # fig= plt.figure()
    # labs = dupe_rates_df.groupby(['group', 'lab_name']).sum().reset_index()
    # sns.scatterplot(data=labs[labs['group'] == 'Same lab same permit'], x='n_samples', y='n_dups', label= 'Same lab same permit')
    # #sns.scatterplot(data=labs[labs['group'] == 'Same lab diff permit'], x='n_samples', y='n_dups', label= 'Same lab different permit')
    # plt.legend
    # plt.title('Number of Duplicates vs. Pairs Sampled by lab')
    # plt.xlabel('Number of samples')
    # plt.ylabel('Number of duplicates')
    # x = 0
    # #Label outlier labs in the figure
    # for i, row in labs.sort_values('n_dups', ascending=False)[['n_samples','n_dups', 'lab_name']].iterrows():
    #     if x >= 7:
    #             break
    #     plt.text(row['n_samples'] * (1 + 0.01), row['n_dups'] * (1 + 0.02) ,str(row['lab_name'])[0:10]+'...', fontsize=6)
    #     x+=1
    # plt.savefig(os.path.join(OUT, f'new_funnel_labs.png'))

    # fig= plt.figure()
    # labs = dupe_rates_df.groupby(['group', 'lab_name']).sum().reset_index()
    # labs['dupe_rate'] = (
    #     1000*labs['n_dups'] / labs['n_samples']).replace(np.inf, 0)
    # sns.scatterplot(data=labs[labs['group'] == 'Same lab same permit'], x='n_samples', y='dupe_rate', label= 'Same lab same permit')
    # #sns.scatterplot(data=labs[labs['group'] == 'Same lab diff permit'], x='n_samples', y='dupe_rate', label= 'Same lab different permit')
    # plt.legend
    # plt.title('Duplicatee rate vs. Pairs Sampled by lab')
    # plt.xlabel('Number of samples')
    # plt.ylabel('Duplicate rate per thousand')
    # x = 0
    # #This loop adds text is labelling certain dupe_rates
    # for i, row in labs.sort_values('dupe_rate', ascending=False)[['n_samples','dupe_rate', 'lab_name']].iterrows():
    #     if x >= 7:
    #             break
    #     plt.text(row['n_samples'] * (1 + 0.01), row['dupe_rate'] * (1 + 0.02) ,str(row['lab_name'])[0:10]+'...', fontsize=6)
    #     x+=1
    # plt.savefig(os.path.join(OUT, f'new_funnel_permits_rate.png'))
    
    print('Done')
    print("Time Elapsed: ", datetime.now()-start)
    engine.dispose()
    if not lcr_tunnel is None:
        lcr_tunnel.close()