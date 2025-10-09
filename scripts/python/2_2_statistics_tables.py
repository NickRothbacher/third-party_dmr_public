import yaml, os
from sqlalchemy import create_engine, text
from sqlalchemy.types import NUMERIC, TEXT
from argparse import ArgumentParser
from tqdm import tqdm
import pdb 
import pandas as pd

from utils import db_connect

def main(config):
    engine, lcr_tunnel = db_connect(config)
    dmr_table_name = config['dmr_table_name']
    print(f'Creating dmr matrix {dmr_table_name}')

    dmr_matrix_sqls = """SELECT COUNT(*) AS NUMBER_OF_DMRS, ROUND(AVG(n_na_params),2) as AVG_NA_PARAMS, ROUND(AVG(n_value_params),2) as AVG_PARAMS_INCLUDED FROM {dmr_table_name}""".format(**locals())
    data = pd.read_sql_query(dmr_matrix_sqls,engine)
    data["state"] = "Aggregate"
    data.to_csv(config['output_directory']+'/summary_stats.csv')
    min_prop = config['prop_shared_params']
    min_shared = config['min_parameters']
    datax = pd.DataFrame()
    datay = pd.DataFrame()
    filterx = """SELECT COUNT(*),ROUND(AVG(n_shared_params),3) AS NUMBER_PAIRS FROM {group_name}"""   
    filtery = """SELECT COUNT(*),ROUND(AVG(n_shared_params),3) AS NUMBER_PAIRS FROM {group_name} WHERE n_shared_params >= {min_shared} AND prop_params_shared >= {min_prop}"""
    group_names = ['group1_'+config['group_results_name'], 'group2_'+config['group_results_name'],'group3_'+config['group_results_name']]                    
    comb_names = ['group1_'+config['group_combs_name'], 'group2_'+config['group_combs_name'],'group3_'+config['group_combs_name']]
    
    for i,group_name in enumerate(group_names):
        read = pd.read_sql_query(filterx.format(**locals()),engine)
        group_namex= comb_names[i]
        read2 = pd.read_sql_query("""SELECT COUNT(*) FROM {group_namex}""".format(**locals()),engine)
        read['group'] = group_name
        read['group_combs_count'] = read2['count'].item()
        datax = pd.concat([datax,read])
        read = pd.read_sql_query(filtery.format(**locals()),engine)
        read['group'] = group_name
        datay = pd.concat([datay,read])
    datax.to_csv(config['output_directory']+'/group_summary_stats.csv')
    datay.to_csv(config['output_directory']+'/group_summary_stats_filtered.csv')
    print(datax)
    print("FILTERED")
    print(datay)
    engine.dispose()
    if not lcr_tunnel is None:
        lcr_tunnel.close()

if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('config_file', default=None)
    args = parser.parse_args()

    with open(args.config_file, 'r') as file:
        config = yaml.safe_load(file)
    main(config)
