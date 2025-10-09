import yaml, os
from sqlalchemy import text
from sqlalchemy.types import NUMERIC, TEXT
from argparse import ArgumentParser
from tqdm import tqdm
import pdb 

from utils import db_connect

def main(config):
    engine, lcr_tunnel = db_connect(config)
    dbapi_conn = engine.connect()
    #READ IN THE DMR TABLE    
    dmr_table_name = config['dmr_table_name']
    print(f'Creating dmr matrix {dmr_table_name}')

    #Open the file with SQL instructions for reading in the table
    with open(config['dmr_matrix_sql']) as f:
        dmr_matrix_sqls = f.read().split(';')[:-1]

    #Create the DMR matrix tables
    for sql in dmr_matrix_sqls:
    #Execute the table
        with dbapi_conn.begin():
            dbapi_conn.execute(text(sql.format(**locals())))

    print('copying data')
    #Read in Each State

    for state in tqdm(config['states']):
        dmr_input = os.path.join(config['output_directory'], state, config['dmr_matrix_fn'])
        print(os.path.exists(dmr_input))
        #CREATE THE STRING
        copy_to_str = "COPY {dmr_table_name} FROM PROGRAM 'awk \"NR == 1 || FNR > 1\" {dmr_input} | cat' DELIMITER ',' HEADER CSV NULL 'NA';"
        #AND READ IT IN
        with dbapi_conn.begin():
            dbapi_conn.execute(text(copy_to_str.format(**locals())))
    

    #WE READ IN THE DMR INDICING INSTRUCTIONS, ALSO CREATES A VIEW SIMILAR MATRIX, AND EXECUTE THEM
    with open(config['dmr_matrix_index_sql']) as f:
        dmr_matrix_sqls = f.read().split(';')[:-1]
    for sql in dmr_matrix_sqls:
        with dbapi_conn.begin():
            dbapi_conn.execute(text(sql.format(**locals())))

    group1_combs_table_name = 'group1_'+config['group_combs_name']
    group1_results_table_name = 'group1_'+config['group_results_name']
    group2_combs_table_name = 'group2_'+config['group_combs_name']
    group2_results_table_name = 'group2_'+config['group_results_name']
    group3_combs_table_name = 'group3_'+config['group_combs_name']
    group3_results_table_name = 'group3_'+config['group_results_name']

    group2a_combs_table_name = 'group2a_'+config['group_combs_name']
    group2a_results_table_name = 'group2a_'+config['group_results_name']

    print(f'creating combinations tables 1 {group1_combs_table_name}')
    
    with open(config['group1_sql']) as f:
        g1_sqls = f.read().split(';')[:-1]
    
    
    with dbapi_conn.begin():
        for sql in g1_sqls:
            dbapi_conn.execute(text(sql.format(**locals())))

    print('creating combination table 2')
    with open(config['group2_sql']) as f:
        g2_sqls = f.read().split(';')[:-1]
    
    with dbapi_conn.begin():
        for sql in g2_sqls:
            dbapi_conn.execute(text(sql.format(**locals())))
    
    print('creating combination table 2a (same permit different origin)')
    with open(config['group2a_sql']) as f:
        g2a_sqls = f.read().split(';')[:-1]
    
    with dbapi_conn.begin():
        for sql in g2a_sqls:
            dbapi_conn.execute(text(sql.format(**locals())))

    print('creating combination table 3')
    with open(config['group3_sql']) as f:
        g3_sqls = f.read().split(';')[:-1]
    
    with dbapi_conn.begin():
        for sql in g3_sqls:
            dbapi_conn.execute(text(sql.format(**locals())))

    if not lcr_tunnel is None:
        lcr_tunnel.close()
    engine.dispose()

if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('config_file', default=None)
    args = parser.parse_args()

    with open(args.config_file, 'r') as file:
        config = yaml.safe_load(file)
    main(config)
