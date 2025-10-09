import pandas as pd
import psycopg2
from sqlalchemy import create_engine
import yaml
import numpy as np
import os
from pathlib import Path
from argparse import ArgumentParser
# read in configured parameters
from utils import db_connect

def main(config):
    engine, tunnel = db_connect(config)

    DMR_MATRIX = configs['dmr_table_name']

    # these combinations tables must exist on the Postgres server
    G1_COMBS = 'group1_'+configs['group_combs_name']
    G2_COMBS = 'group2_'+configs['group_combs_name']
    G3_COMBS = 'group3_'+configs['group_combs_name']

    combs_dict = {'group1':G1_COMBS,'group2':G2_COMBS,'group3':G3_COMBS,}



    # these results tables must exist on the Postgres server
    G1_RESULTS = 'group1_'+configs['group_results_name']
    G2_RESULTS = 'group2_'+configs['group_results_name']
    G3_RESULTS = 'group3_'+configs['group_results_name']

    results_dict = {'group1':G1_RESULTS,'group2':G2_RESULTS,'group3':G3_RESULTS,}

    # these results tables must exist on the Postgres server
    G1_mped_diff = 'group1_'+configs['group_mped_diff']
    G2_mped_diff = 'group2_'+configs['group_mped_diff']
    G3_mped_diff = 'group3_'+configs['group_mped_diff']
    mped_diff_dict = {'group1':G1_mped_diff,'group2':G2_mped_diff,'group3':G3_mped_diff,}

    #print(os.system('parameter_code_lookup.csv'))
    parameters = pd.read_csv(Path(configs['shared_data_directory'])/"parameter_code_lookupcsv.csv")
    stat_basecodes = pd.read_csv(Path(configs['shared_data_directory'])/ "statistical_base_code_descriptions.csv",low_memory=False)
    value_code = {}	
    value_code['Q1']= 'Quantity'
    value_code['Q2']= 'Quantity'
    value_code['C1']= 'Concentration'
    value_code['C2']= 'Concentration'
    value_code['C3']= 'Concentration'

    def construct_dmr_dicts(ids, values):
        """Convert string lists of IDs and values to dictionary with {ID: value}.

        Args:
            ids (str): List of parameter IDs as string separated by /.
            values (str): List of values as string separated by /.
        Returns:
            dmr_dict (dict): Dictionary of parameter ID-value pairs
        """
        #print(ids)
        parameters = ids.split('/')
        dmrs = values.split('/')

        dmr_dict = dict(zip(parameters, dmrs))

        return dmr_dict
    construct_dmr_dicts = np.vectorize(construct_dmr_dicts)

    def decode_param(params):
        #split the parameter names by .
        split_params = [param.split(".") for param in params]
        new_names = []
        #for each of the total parameter names,
        for i,param_delims in enumerate(split_params):
            placeholder = []

            #first convert the first param delim
            placeholder.append(parameters[parameters['parameter_code']==param_delims[0]].parameter_desc.item())
            
            #then second param delim
            placeholder.append(value_code[param_delims[1]])

            #then third param delim
            placeholder.append(stat_basecodes[stat_basecodes['statistical_base_code']==param_delims[2]].statistical_base_short_desc.item())
            new_names.append("|".join(placeholder))
        
        return new_names


    def load_data(group_index,sim_low,sim_upper,min_n_params, max_n_params,samples,engine):
            group = pd.read_sql("""SELECT a.npdes_permit_id, a.similar_npdes_permit_id, 
                                    a.rowid, a.similar_rowid, 
                                    a.similarity, a.n_shared_params, b.required_params, b.dmr_data, c.similar_dmr_data, c.similar_required_params, b.reported_params, c.similar_reported_params
                        FROM {0} a
                        INNER JOIN {1} b
                            ON a.rowid = b.rowid 
                        INNER JOIN similar_{1} c 
                            ON a.similar_rowid = c.similar_rowid 
                        WHERE similarity >= {2} AND similarity < {3} AND n_shared_params >= {4} and n_shared_params < {5}
                        ORDER BY RANDOM() LIMIT {6};""".format(results_dict['group'+str(group_index)],
                                                                DMR_MATRIX,
                                                                sim_low,
                                                                sim_upper,
                                                                min_n_params, max_n_params,
                                                                samples), con=engine)
            return group

    def load_data_consecutive_periods(group_index,sim_low,sim_upper,min_n_params, max_n_params,samples,engine):
        group = pd.read_sql("""SELECT a.npdes_permit_id, a.similar_npdes_permit_id, 
                                a.rowid, a.similar_rowid, 
                                a.similarity, a.n_shared_params, b.required_params, b.dmr_data, c.similar_dmr_data, c.similar_required_params, b.reported_params, c.similar_reported_params
                        FROM {0} a
                        INNER JOIN {1} diffs
                        ON a.combid = diffs.combid
                        INNER JOIN  {2} b
                        ON a.rowid = b.rowid 
                        INNER JOIN similar_{2} c 
                        ON a.similar_rowid = c.similar_rowid 
                        WHERE (diffs.same_period = 1 or diffs.one_period = 1) 
                        AND similarity >= {3} 
                        AND similarity < {4} 
                        AND n_shared_params >= {5} 
                        AND n_shared_params < {6}
                        ORDER BY RANDOM() LIMIT {7};""".format(results_dict['group'+str(group_index)],
                                                            mped_diff_dict['group'+str(group_index)],
                                                            DMR_MATRIX,
                                                            sim_low,
                                                            sim_upper,
                                                            min_n_params, max_n_params,
                                                            samples), con=engine)
        return group

    def construct_overlapping(df,x):
        params1 = df['required_params'].split("/")
        vals1   = df['dmr_data'].split("/")

        params2 = df['similar_required_params'].split("/")
        vals2   = df['similar_dmr_data'].split("/")
        
        overlapping_params = []
        overlapping_vals   = []

        intersection = set(params1).intersection(set(params2))

        for i,param in enumerate(intersection):

            #do not include if none of the pairs have a parameter that is valid
            if vals1[params1.index(param)] == '*' and vals2[params2.index(param)] == "*":
                pass
            else:
                #if a param is in both of the two dmrs, store it and also store the relevent value
                overlapping_params.append(param)
                try:
                    overlapping_vals.append([vals1[params1.index(param)],vals2[params2.index(param)]])
                except:
                    print(f"faulting at {x}, {intersection}, {overlapping_vals}")
                    return [0,0,0,0]
        overlapping_params1 = "/".join(overlapping_params)
        overlapping_params_converted = "/".join(decode_param(overlapping_params))
        overlapping_dmr_data1,overlapping_dmr_data2    = zip(*overlapping_vals)
        return [overlapping_params_converted,overlapping_params1,"/".join(overlapping_dmr_data1),"/".join(overlapping_dmr_data2)]

    def group_melter(group,gnum):
        """"This group melts the parameter string and their values"""
        group["Group"] = str(gnum)
        group_ = group.rename(columns={'included_params':"B",'readable_included_labels':"A",
            'included_vals':"C", 'similar_included_vals':"D"})
        value_vars_=["A","B","C","D"]

        id_vars_ = [x for x in group_.columns if (x not in value_vars_) and x != "included_params"]
        group_melted = group_[(group_['n_shared_params' ]>= 5) & (group_['n_shared_params'] <= 20)].melt(id_vars=id_vars_,value_vars=value_vars_).sort_values(by=['rowid','similar_rowid','variable','similarity'])    
        
        for i in range(7):
            column_name = "Parameter"+ str(i+1)
            group_melted[column_name] = np.nan

        group_melted["n_shared_params"] = group_melted["n_shared_params"].astype(str)
        for i, row in group_melted.iterrows():
            split = row["value"].split("/")
            #Only keep the index rows for the first row:
            for column_name in ['npdes_permit_id', 'similar_npdes_permit_id', 'similarity','n_shared_params',"Group"]:
                if row["variable"] != "A":
                    try:
                        group_melted.at[i,column_name] = np.nan
                    except:
                        group_melted.at[i,column_name] = ""
            
            for x,param in enumerate(split):
                column_name = "Parameter" + str(x+1)
                group_melted.loc[i,column_name] = param
                if x > 20:
                    break
            group_melted["similarity"] = group_melted["similarity"].round(3)

        group_melted
        return group_melted.drop(["variable","value","rowid","similar_rowid"],axis=1)


    def group_converter(group_index,engine,lower,upper,min_n_params, max_n_params, samples):
        if configs['consecutive_periods']:
            group = load_data_consecutive_periods(group_index,lower,upper,min_n_params, max_n_params,samples,engine)
        else:
            group = load_data(group_index,lower,upper,min_n_params, max_n_params,samples,engine)
    
        "Master function, gets the intersectiong set and creates the following four columns"
        group["readable_included_labels"]         = ""
        group["included_params"]                  = ""
        group["included_vals"]                   = ""
        group["similar_included_vals"]           = ""
        print(group.shape)
        for i in range(group.shape[0]):
            #if there are no intersecting params, continue
            if group.loc[i]['required_params'] is np.nan: 
                print(f"AT INDEX {i}")
                continue
            try:
                params1 = group.loc[i]['required_params']
            except:
                print(group.loc[i]['required_params'])
                print(group.loc[i]['required_params'].item())
            params1 = params1.split("/")
            vals1   = group.loc[i]['dmr_data'].split("/")

            params2 = group.loc[i]['similar_required_params'].split("/")
            vals2   = group.loc[i]['similar_dmr_data'].split("/")

            overlapping_params = []
            overlapping_vals   = []

            intersection = set(params1).intersection(params2)

            for param in intersection:
                try:
                #do not include if none of the pairs have a parameter that is valid
                    if vals1[params1.index(param)] == '*' and vals2[params2.index(param)] == "*":
                        pass
                    else:
                    #if a param is in both of the two dmrs, store it and also store the relevent value
                        overlapping_params.append(param)
                        overlapping_vals.append([vals1[params1.index(param)],vals2[params2.index(param)]])
                except:
                    print(param,vals1)
                    print(param,vals2)
                    return -20
            overlapping_params1 = "/".join(overlapping_params)
            overlapping_params_converted = "/".join(decode_param(overlapping_params))
            overlapping_dmr_data1,overlapping_dmr_data2    = zip(*overlapping_vals)


            #res = construct_overlapping(row,i)
            group.at[i,"readable_included_labels"] = overlapping_params_converted
            group.at[i,"included_params"]          = overlapping_params1
            group.at[i,"included_vals"]            = "/".join(overlapping_dmr_data1)
            group.at[i,"similar_included_vals"]    = "/".join(overlapping_dmr_data2)
        group[['npdes_permit_id', "rowid","similar_rowid",'similar_npdes_permit_id',
            'similarity', 'n_shared_params',
            'included_params','included_vals',
            'similar_included_vals','readable_included_labels']].sort_values(by=['similarity'])
        group_melted = group_melter(group,group_index)
        
        return  group[['npdes_permit_id', 'similar_npdes_permit_id',"similar_rowid","rowid",
            'similarity', 'n_shared_params',
            'included_params','included_vals',
            'similar_included_vals','readable_included_labels']]
    
    group1 = group_converter(1,engine,1,1.1,5, 8, 4)
    melted = group_melter(group1,1).fillna('')
    melted.to_csv(os.path.join(config['output_directory'], f"melted_group1_{DMR_MATRIX}_exact.csv"),index=False)
    melted.to_latex(os.path.join(config['output_directory'], f"melted_group1_{DMR_MATRIX}_exact.tex"),index=False)

    group1 = group_converter(1,engine,0.95,1,5, 8, 4)
    melted = group_melter(group1,1).fillna('')
    melted.to_csv(os.path.join(config['output_directory'], f"melted_group1_{DMR_MATRIX}.csv"),index=False)
    melted.to_latex(os.path.join(config['output_directory'], f"melted_group1_{DMR_MATRIX}.tex"),index=False)

    group2 = group_converter(2,engine,1,1,5, 8, 4)
    melted = group_melter(group2,2).fillna('')
    melted.to_csv(os.path.join(config['output_directory'], f"melted_group1_{DMR_MATRIX}_exact.csv"),index=False)
    melted.to_latex(os.path.join(config['output_directory'], f"melted_group1_{DMR_MATRIX}_exact.tex"),index=False)

    group2 = group_converter(2,engine,0.95,1,5, 8, 4)
    melted = group_melter(group2,2).fillna('')
    melted.to_csv(os.path.join(config['output_directory'], f"melted_group1_{DMR_MATRIX}.csv"),index=False)
    melted.to_latex(os.path.join(config['output_directory'], f"melted_group1_{DMR_MATRIX}.tex"),index=False)
    
    engine.dispose()
    if not tunnel is None:
        tunnel.close()
if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('config_file', default=None)
    args = parser.parse_args()
    with open(args.config_file, 'r') as file:
        configs = yaml.safe_load(file)
    
    main(configs)