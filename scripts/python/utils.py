###############################################################################
# Contains utility functions (in Python) used throughout analysis pipeline.
#
# Author(s):Ghazi Randhawa, Vicente Guerra, Nic Rothbacher
#
# TO DO:
#   -
#
###############################################################################

from io import StringIO
from itertools import combinations
import csv
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import jellyfish

import sshtunnel
import yaml
from sqlalchemy import create_engine, inspect

### facility classification functions

def get_sic_category(sic):
    """Returns broad SIC category.
    """

    if pd.isna(sic):
        return 'NA'
    
    sic = int(sic)
   
    sic_two_digits = int(str(sic)[:-2])
    if sic_two_digits < 10:
        return 'Agriculture, Forestry, and Fishing'
    if sic_two_digits < 15:
        return 'Mining'
    if sic_two_digits < 18:
        return 'Construction'
    if sic_two_digits < 40:
        return 'Manufacturing'
    if sic_two_digits < 49:
        return 'Transportation and Communications'
    if sic_two_digits < 50 and ((sic < 4940 or sic > 4952) and sic < 4970):
        return 'Utilities (Other)'
    if sic_two_digits < 50 and ((sic > 4940 and sic < 4953) or sic == 4971):
        return 'Utilities (Wastewater, Sewage, and Water Supply)'
    if sic_two_digits < 70:
        return 'Trade, Retail, Finance, Insurance, and Real Estate'
    if sic_two_digits < 90:
        return 'Services'
    if sic_two_digits < 99:
        return 'Public Administration'
    else:
        return 'Nonclassifiable'
get_sic_category = np.vectorize(get_sic_category, otypes=[str])


def heirarchical_classification(row):
    """
    ww: wastewater treatment plant
    0: agriculture, forestry and fishing
    1: mining
    2: construction
    3: manufacturing
    4: transportation, telecom
    5: utilities: other
    6: utilities: sewage and water supply
    7: trade, retail etc.
    8: services
    9: public admin
    """

    if row.wastewater_permit_flag == 1:
        return 'ww'

    if ('wwtp' in row.facility_name.lower() or
        'wastewater' in row.facility_name.lower() or
        'treatment' in row.facility_name.lower() or
        'waste water' in row.facility_name.lower() or
        'tp' in row.facility_name.lower() or
        'wwtf' in row.facility_name.lower() or
        'tf' in row.facility_name.lower() or 
        'wwrp' in row.facility_name.lower()):
        return 'ww'
    else:
        return row.sic_category


def get_single_sic_category_per_entity(sic_codes, grouping):
    single_categories = None
    
    if grouping == 'permit':
        entities = sic_codes['npdes_permit_id'].unique()
    elif grouping == 'facility':
        entities = sic_codes['facility_uin'].unique()

    for entity in entities:
        if grouping == 'permit':
            entity_rows = sic_codes[sic_codes['npdes_permit_id'] == entity]
        elif grouping == 'facility':
            entity_rows = sic_codes[sic_codes['facility_uin'] == entity]
        primary_rows = entity_rows[entity_rows['primary_indicator_flag'] == 'Y']
        secondary_rows = entity_rows[entity_rows['primary_indicator_flag'] == 'N']

        if len(primary_rows) == 1:
            category = primary_rows.iloc[0, :]['sic_category']
        elif len(primary_rows) > 1:
            if len(primary_rows[primary_rows['sic_category'] == 'Utilities (Wastewater, Sewage, and Water Supply)']) > 0:
                category = 'Utilities (Wastewater, Sewage, and Water Supply)'
            else:
                if len(primary_rows['sic_category'].unique()) == 1:  # if it's the same category multiple times
                        category = primary_rows.iloc[0, :]['sic_category']  # then just take the first row's category 
                else:
                    category = 'Multiple'
        else:  # if no primary rows
            if len(secondary_rows) == 1:
                category = secondary_rows.iloc[0, :]['sic_category']
            elif len(secondary_rows) > 1:
                if len(secondary_rows[secondary_rows['sic_category'] == 'Utilities (Wastewater, Sewage, and Water Supply)']) > 0:
                    category = 'Utilities (Wastewater, Sewage, and Water Supply)'
                else:
                    if len(secondary_rows['sic_category'].unique()) == 1:  # if it's the same category multiple times
                        category = secondary_rows.iloc[0, :]['sic_category']  # then just take the first row's category 
                    else:
                        category = 'Multiple'

        single_category = pd.DataFrame()
        if grouping == 'permit':
            single_category['npdes_permit_id'] = [entity]
        elif grouping == 'facility':
            single_category['facility_uin'] = [entity]
        single_category['sic_category'] = [category]

        if single_categories is None:
            single_categories = single_category
        else:
            single_categories = pd.concat([single_categories, single_category])

    return single_categories


# PostgreSQL ------------------------------------------------------------------

# post data to the PostgreSQL database
def psql_insert_copy(table_name, conn, keys, data_iter):
    """Execute SQL statement inserting data.

    Source: https://pandas.pydata.org/pandas-docs/stable/user_guide/io.html#io-sql-method.

    Args:
        table_name: SQL table name.
        conn: Either sqlalchemy.engine.Engine or sqlalchemy.engine.Connection.
        keys: Column names (as a list of strings).
        data_iter: Iterable that iterates the values to be inserted.
    """
    # gets a DBAPI connection that can provide a cursor
    dbapi_conn = conn.connection

    with dbapi_conn.cursor() as cur:
        s_buf = StringIO()
        writer = csv.writer(s_buf)
        writer.writerows(data_iter)
        s_buf.seek(0)

        columns = ', '.join('"{}"'.format(k) for k in keys)
        sql = 'COPY {} ({}) FROM STDIN WITH CSV'.format(
            table_name, columns)
        cur.copy_expert(sql=sql, file=s_buf)


# general auxiliary functions -------------------------------------------------

def construct_dmr_dicts(ids, values):
    """Convert string lists of IDs and values to dictionary with {ID: value}.

    Args:
        ids (str): List of parameter IDs as string separated by /.
        values (str): List of values as string separated by /.
    Returns:
        dmr_dict (dict): Dictionary of parameter ID-value pairs
    """

    parameters = ids.split('/')
    dmrs = values.split('/')

    dmr_dict = dict(zip(parameters, dmrs))

    return dmr_dict
construct_dmr_dicts = np.vectorize(construct_dmr_dicts)


def intersection_params(dmr_dict_1, dmr_dict_2):
    """
    Calculates the intersection of parameters of two DMRs.
    """
    intersection = set(dmr_dict_1.keys()).intersection(dmr_dict_2.keys())
    n = len(intersection)
    intersection = frozenset(intersection)

    max_m = max(len("".join([dmr_dict_1[k] for k in intersection])), len(
        "".join([dmr_dict_2[k] for k in intersection])))
    return n, max_m, intersection
# vectorizing matters to get the output correctly
intersection_params = np.vectorize(intersection_params)


def intersection_lev_dist(dmr_dict_1, dmr_dict_2, remove_shared_NAs = True):
    """
    Calculates the Levenshtein distance between the parameter values in the parameter
    intersection of two DMRs.

    Parameters:
    dmr_dict_1 (dict): dictionary of parameter id value pairs
    dmr_dict_2 (dict): dictionary of parameter id value pairs

    Returns:
    n (int): number of shared parameters in the two id lists
    d (int): levenshtein distance of two overlapping values

    max_m (int): maximum number of characters in shared parameters
    intersection (frozenset): set of shared parameters
    """
    #pdb.set_trace()
    intersection = set(dmr_dict_1.keys()).intersection(dmr_dict_2.keys())

    if remove_shared_NAs:
        to_remove = []
        for k in intersection:
            if dmr_dict_1[k] == '*' and dmr_dict_2[k] == '*':
                to_remove.append(k)

        intersection = [k for k in intersection if not k in to_remove]
   
    x1 = "/".join([dmr_dict_1[k] for k in intersection])
    x2 = "/".join([dmr_dict_2[k] for k in intersection])

    n = len(intersection)
   #adding forward slashes because it is causing errors
    max_m = max(len("/".join([dmr_dict_1[k] for k in intersection])), len(
        "/".join([dmr_dict_2[k] for k in intersection])))
    d = int(jellyfish.levenshtein_distance(x1, x2))

    intersection = frozenset(intersection)

    return n, d, max_m, intersection

intersection_lev_dist = np.vectorize(intersection_lev_dist)



def intersection_lev_dist_noslash(dmr_dict_1, dmr_dict_2, remove_shared_NAs = True):
    """
    Calculates the Levenshtein distance between the parameter values in the parameter
    intersection of two DMRs.

    Parameters:
    dmr_dict_1 (dict): dictionary of parameter id value pairs
    dmr_dict_2 (dict): dictionary of parameter id value pairs

    Returns:
    n (int): number of shared parameters in the two id lists
    d (int): levenshtein distance of two overlapping values

    max_m (int): maximum number of characters in shared parameters
    intersection (frozenset): set of shared parameters
    """
    #pdb.set_trace()
    intersection = set(dmr_dict_1.keys()).intersection(dmr_dict_2.keys())

    if remove_shared_NAs:
        to_remove = []
        for k in intersection:
            if dmr_dict_1[k] == '*' and dmr_dict_2[k] == '*':
                to_remove.append(k)

        intersection = [k for k in intersection if not k in to_remove]
   
    x1 = "".join([dmr_dict_1[k] for k in intersection])
    x2 = "".join([dmr_dict_2[k] for k in intersection])

    n = len(intersection)
   #adding forward slashes because it is causing errors
    max_m = max(len("".join([dmr_dict_1[k] for k in intersection])), len(
        "".join([dmr_dict_2[k] for k in intersection])))
    d = int(jellyfish.levenshtein_distance(x1, x2))

    intersection = frozenset(intersection)

    return n, d, max_m, intersection

intersection_lev_dist_noslash = np.vectorize(intersection_lev_dist_noslash)


def intersection_lev_dist_bypart(dmr_dict_1, dmr_dict_2, remove_shared_NAs = True):
    """
    Calculates the Levenshtein distance between the parameter values in the parameter
    intersection of two DMRs. It achieves this by calculating the LV distance parameter by parameter.

    Parameters:
    dmr_dict_1 (dict): dictionary of parameter id value pairs
    dmr_dict_2 (dict): dictionary of parameter id value pairs

    Returns:
    n (int): number of shared parameters in the two id lists
    d (int): levenshtein distance of two overlapping values

    max_m (int): maximum number of characters in shared parameters
    intersection (frozenset): set of shared parameters
    """
    intersection = set(dmr_dict_1.keys()).intersection(dmr_dict_2.keys())
    
    if remove_shared_NAs:
        to_remove = []
        for k in intersection:
            if dmr_dict_1[k] == '*' and dmr_dict_2[k] == '*':
                to_remove.append(k)

        intersection = [k for k in intersection if not k in to_remove]
    n = len(intersection)
    #adding forward slashes because it is causing errors
    max_m = max(len("".join([dmr_dict_1[k] for k in intersection])), len(
        "".join([dmr_dict_2[k] for k in intersection])))
    len1 = 0
    d=0
    #for each key in intersection
    for key in intersection:
        #get the value of each parameter
        x1 = dmr_dict_1[key]
        x2 = dmr_dict_2[key]
        #find the levinstien distance between each value of the parameter
        d += int(jellyfish.levenshtein_distance(x1, x2))
        #Find the maximum number of relevent chars for each of the parameters
        len1 += max(len(x1),len(x2))
    
    max_m = len1
    
    intersection = frozenset(intersection)
    
    return n, d, max_m, intersection

intersection_lev_dist_bypart = np.vectorize(intersection_lev_dist_bypart)

#DEPRECATED
# function to stratify the placebo group based on the proportions of each lab
# (modified from https://towardsdatascience.com/stratified-random-sampling-using-python-and-pandas-1c84f0362ebc)
# def stratify_data(df_data, stratify_column_name, stratify_values, stratify_input, props=False, random_state=None, replace=False):
#     """Stratifies data according to the values and proportions passed in
    
#     From old README: \"General stratification function for a single variable. In
#     order to stratify using multiple variables just add a variable that
#     concatenates the variables you want to stratify on, and use the concatenated
#     variable as the stratification variable.\"

#     Args:
#         df_data (DataFrame): source data
#         stratify_column_name (str): The name of the single column in the dataframe that holds the data values that will be used to stratify the data
#         stratify_values (list of str): A list of all of the potential values for stratifying e.g. "Male, Graduate", "Male, Undergraduate", "Female, Graduate", "Female, Undergraduate"
#         stratify_input (list of float): A list of numbers representing either the desired size of the groups or propotions for stratifying. In case of props, e.g. 0.4, 0.4, 0.2, 0.2, The list values must add up to 1 and must match the number of values in stratify_values
#         random_state (int, optional): sets the random_state. Defaults to None.
#     Returns:
#         DataFrame: a new dataframe based on df_data that has the new proportions represnting the desired strategy for stratifying
#     """
#     df_stratified = pd.DataFrame(
#         columns=df_data.columns)  # Create an empty DataFrame with column names matching df_data

#     if props == True:
#         pos = -1
#         # iterate over the stratify values (e.g. "Male, Undergraduate" etc.)
#         for i in range(len(stratify_values)):
#             pos += 1
#             if pos == len(stratify_values) - 1:
#                 # if this is the final iteration make sure we calculate the number of values for the last set such that the return data has the same number of rows as the source data
#                 ratio_len = len(df_data) - len(df_stratified)
#             else:
#                 # Calculate the number of rows to match the desired proportion
#                 ratio_len = int(len(df_data) * stratify_input[i])

#             # Filter the source data based on the currently selected stratify value
#             df_filtered = df_data[df_data[stratify_column_name]
#                                   == stratify_values[i]]
#             # Sample the filtered data using the calculated ratio
#             df_temp = df_filtered.sample(
#                 replace=replace, n=ratio_len, random_state=random_state)

#             # Add the sampled / stratified datasets together to produce the final result
#             df_stratified = pd.concat([df_stratified, df_temp])
#     else:  # If the proportions are not passed in, then we will consider the number of rows of each group
#         for i in range(len(stratify_values)):
#             df_filtered = df_data[df_data[stratify_column_name]
#                                   == stratify_values[i]]
#             # sample the number of obs provided for each group
#             df_temp = df_filtered.sample(
#                 replace=replace, n=stratify_input[i], random_state=random_state)

#             df_stratified = pd.concat([df_stratified, df_temp])

#     return df_stratified  # Return the stratified, re-sampled data


#DEPRECATED
# def placebo_strata(entity_df, placebo_df, strata_group):
#     """
#     Stratifies data from the placebo set based on the number of DMRs in each strata group
#     of the entity data.

#     Args:
#         entity_df (DataFrame): entity data (the one we want to mimic)
#         placebo_df (DataFrame): placebo data (the "donor" dataset)
#         strata_group (str): the name of the column in the placebo data that will be used to stratify the data
#     Returns:
#         DataFrame: a placebo dataset that mimics that of the target entity
#     """
#     entity_df = entity_df.reset_index(drop=True)
#     entity_df['index'] = entity_df.index
#     strata_groups = entity_df.groupby(
#         [strata_group]).size().to_frame(name='count').reset_index()
#     strata_groups_placebo = placebo_df.groupby(
#         [strata_group]).size().to_frame(name='count').reset_index()
#     strata_groups_placebo = strata_groups_placebo.rename(
#         columns={'count': 'count_placebo'})
#     strata_groups = strata_groups.merge(
#         strata_groups_placebo, how='left', on=strata_group)

#     return strata_groups


'''def combs_set(df, date_id):
    """ Takes as input a set of DMRs and returns the set of all possible DMR pairs. Returns None if there are no combinations

    Args:
        df (DataFrame): a dataframe of DMRs
        date_id (str): the name of the column in the dataframe that holds the date id (e.g., MONITORING_PERIOD_END_DATE)
    Returns:
        DataFrame: a dataframe of all possible DMR pairs
    """
    # Keep only relevant columns
    df = df[['rowid', 'NPDES_PERMIT_ID', date_id, 'submission_origin', 'lab_name',
             'DMR_data', 'dmr_dict', 'n_NA_params', 'n_value_params', 'ttl_n_chars']]
    similar_df = df.add_prefix('similar_')
    # Calculate the combinations of DMRs
    combs = combinations(df.loc[:, ('rowid')], 2)

    combs_matrix = pd.DataFrame(list(combs)).rename(
        columns={0: 'rowid', 1: 'similar_rowid'})
    if combs_matrix.shape[0] == 0:
        return None
    # Construct the DMR pairs dataset
    combs_matrix = combs_matrix.merge(
            df, how='inner', on='rowid', copy=False)
    combs_matrix = combs_matrix.merge(
            similar_df, how='inner', on='similar_rowid', copy=False)

    return combs_matrix'''


# general similarity score functions ------------------------------------------
import pdb
def run_sim_calcs_test(df):
    """Calculates similarity between DMR pairs using selected utility function.

    Args:
        df (pd.DataFrame): Matrix of all sampled DMR pairs (one row per pair,
                           with 'similar_' prefix at the beginning of cols. for
                           second DMR in pair).

    Returns:
        pd.DataFrame of DMR similarity measures for each pair.
    """
    n, d, max_m, intersection  = intersection_lev_dist(df['dmr_dict'], df['similar_dmr_dict'])
    n_noslash, d_noslash, max_m_noslash, intersection_noslash  = intersection_lev_dist_noslash(df['dmr_dict'], df['similar_dmr_dict'])
    n_bypart, d_bypart, max_m_bypart, intersection_bypart  = intersection_lev_dist_bypart(df['dmr_dict'], df['similar_dmr_dict'])

    df['n_shared_params'] = n
    df['max_n_relevant_chars'] = max_m
    df['intersection_params'] = intersection
    df['dist'] = d
    
    df['n_shared_params_noslash'] = n_noslash
    df['max_n_relevant_chars_noslash'] = max_m_noslash
    df['intersection_params_noslash'] = intersection_noslash
    df['dist_noslash'] = d_noslash
    
    
    df['n_shared_params_bypart'] = n_bypart
    df['max_n_relevant_chars_bypart'] = max_m_bypart
    df['intersection_params_bypart'] = intersection_bypart
    df['dist_bypart'] = d_bypart



    df = df.assign(min_n_na_params = lambda x: np.minimum(x.n_NA_params, x.similar_n_NA_params),min_n_value_params = lambda x: np.minimum(x.n_value_params, x.similar_n_value_params),max_n_value_params = lambda x: np.maximum(x.n_value_params, x.similar_n_value_params))

    df = df.assign(similarity = lambda x: 1 - x.dist/x.max_n_relevant_chars,prop_params_shared = lambda x: x.n_shared_params/x.max_n_value_params)
    df = df.assign(similarity_noslash = lambda x: 1 - x.dist_noslash/x.max_n_relevant_chars_noslash,prop_params_shared_noslash = lambda x: x.n_shared_params_noslash/x.max_n_value_params)
    
    df = df.assign(similarity_bypart = lambda x: 1 - x.dist_bypart/x.max_n_relevant_chars_bypart,prop_params_shared_bypart = lambda x: x.n_shared_params_bypart/x.max_n_value_params)

    return df




def run_sim_calcs(df):
    """Calculates similarity between DMR pairs using selected utility function.

    Args:
        df (pd.DataFrame): Matrix of all sampled DMR pairs (one row per pair,
                           with 'similar_' prefix at the beginning of cols. for
                           second DMR in pair).

    Returns:
        pd.DataFrame of DMR similarity measures for each pair.
    """

    n, d, max_m, intersection  = intersection_lev_dist_bypart(df['dmr_dict'], df['similar_dmr_dict'])
 

    df['n_shared_params'] = n
    df['max_n_relevant_chars'] = max_m
    df['intersection_params'] = intersection
    df['dist'] = d


    df = df.assign(min_n_na_params    = lambda x: np.minimum(x.n_na_params, x.similar_n_na_params),
                   min_n_value_params = lambda x: np.minimum(x.n_value_params, x.similar_n_value_params),
                   max_n_value_params = lambda x: np.maximum(x.n_value_params, x.similar_n_value_params))

    df = df.assign(similarity = lambda x: 1 - x.dist/x.max_n_relevant_chars,
                   prop_params_shared = lambda x: x.n_shared_params/x.max_n_value_params)
    return df

'''def similarity_combs_dmr_matrix(dmr_matrix, permit_var, date_id, diff_dates=False, permit_subgrouping='None'):
    """
    Calculates the similarity metric for the combinations of every group in the data.

    Args:
        dmr_matrix (DataFrame): a dataframe of DMRs
        permit_var (str): the name of the column that holds the permit id
        date_id (str): the name of the column in the dataframe that holds the date id (e.g., MONITORING_PERIOD_END_DATE)
        diff_dates (bool, optional): whether or not to filter out the same dates. Defaults to False.
        permit_subgrouping (str): The type of subgrouping to use. Options are: 'None'; 'Only same permits', which only keeps DMR pairs from the same permit, 'Only different permits', which only keeps DMR pairs from different permits
    Returns:
        DataFrame: a new dataframe with the similarity metric for every combination in a particular group
     Raises:
         ValueError: if length of the dmr_matrix is less than 2, no combinations are possible.
    """
    combs_matrix = combs_set(dmr_matrix, date_id)

    if combs_matrix is None:
        raise ValueError('dmr_matrix must be len >= 2')

    # Filter out the same dates if desired
    if diff_dates == True:
        combs_matrix = combs_matrix[combs_matrix[date_id]
                                    != combs_matrix['similar_' + date_id]]
    else:
        combs_matrix = combs_matrix

    if permit_subgrouping == 'Only same permits':
        combs_matrix = combs_matrix[combs_matrix[permit_var]
                                    == combs_matrix['similar_' + permit_var]]
    elif permit_subgrouping == 'Only different permits':
        combs_matrix = combs_matrix[combs_matrix[permit_var]
                                    != combs_matrix['similar_' + permit_var]]
    else:
        combs_matrix = combs_matrix

    combs_matrix = combs_matrix.reset_index(drop=True)

    # Calculate the similarity metric
    dist_result = intersection_lev_dist(
        combs_matrix['dmr_dict'], combs_matrix['similar_dmr_dict'])
    # NOTE: If the code is taking too much time it might be beacuse of the transposition of 'dist_result'.
    dist_result = pd.DataFrame(dist_result).T
    combs_matrix['n_shared_params'] = dist_result[0]
    combs_matrix['dist'] = dist_result[1]
    combs_matrix['max_n_relevant_chars'] = dist_result[2]
    combs_matrix['intersection_params'] = dist_result[3]

    # Auxiliary variables
    combs_matrix = combs_matrix.assign(min_n_NA_params=lambda x: np.minimum(x.n_NA_params, x.similar_n_NA_params),
                                       min_n_value_params=lambda x: np.minimum(x.n_value_params, x.similar_n_value_params))
    combs_matrix = combs_matrix.assign(
        similarity=lambda x: 1 - x.dist/x.max_n_relevant_chars)

    return combs_matrix'''


# lab-level similarity score functions ----------------------------------------
## DEPRECATED
# @ray.remote
# def entity_dup_rates_dmrset_strata(dmr_matrix, entity_var, entity, strata_group, placebo_set='Universe minus entity',  balance_entity_vs_placebo=False, n_placebo_groups=1, permit_subgrouping='None', diff_dates=False, return_rawdata=False):
#     '''
    
#     From old README: \"Calculates the duplication/similarity rate for a particular 
#     entity as well as M placebo duplication rates for the entity. 
#     Allows for calculating the placebo duplication rate with stratification.\"
    
#     dmr_matrix: DMR matrix (of a state)
#     entity_var: entity variable (lab or permit)
#     entity: specific entity
#     strata_group: strata group. We have used: 'intersection_params', 'wastewater_permit_flag'
#     placebo_set: 'Universe minus entity' means that we would use the universe of DMRs in the DMR matrix minus those from the entity we are comparing to; other values: 'Permittee' and 'Lab'.
#     n_placebo_groups: number of placebo groups to create
#     diff_permit: whether to use DMRs from the same entity to calculate the duplication rate
#     diff_dates: whether to use DMRs from the same date to calculate the duplication rate
#     '''

#     # Create useful dfs
#     dup_rates_df = pd.DataFrame()
#     df = pd.DataFrame()
#     entity_df = dmr_matrix[dmr_matrix[entity_var] == entity]

#     # Determine the placebo set
#     if placebo_set == 'Universe minus entity':
#         placebo_set_df = dmr_matrix[dmr_matrix[entity_var] != entity]
#         placebo_set_df['index'] = placebo_set_df.index
#     else:
#         # Keep the DMRs from the set we choose, and remove DMRs from the entity we are comparing to
#         placebo_set_df = dmr_matrix[dmr_matrix['submission_origin']
#                                     == placebo_set]
#         placebo_set_df = placebo_set_df[(placebo_set_df[entity_var] != entity)]
#         placebo_set_df['index'] = placebo_set_df.index

#     # Create the strata groups
#     strata_df_full = placebo_strata(entity_df, placebo_set_df, strata_group)
#     # Keep only those groups with more DMR pairs in the placebo than in the comparison group
#     strata_df = strata_df_full[strata_df_full['count_placebo']
#                                >= strata_df_full['count']].reset_index(drop=True)

#     # if (len(strata_df) > 1):
#     if ((balance_entity_vs_placebo == True) & (strata_group != 'index')):
#         # Filter out DMRs from the entity that don't have a placebo counterpart
#         entity_df = entity_df[entity_df[strata_group].isin(
#             strata_df[strata_group])]

#     # ENTITY-LEVEL DUPLICATION RATE
#     entity_groups_similarity = similarity_combs_dmr_matrix(
#         entity_df, 'NPDES_PERMIT_ID', 'MONITORING_PERIOD_END_DATE', permit_subgrouping=permit_subgrouping, diff_dates=diff_dates)

#     if (len(entity_groups_similarity) > 1):
#         entity_groups_similarity = entity_groups_similarity[
#             entity_groups_similarity['n_shared_params'] > 0]
#         entity_groups_similarity['data_type'] = 'lab'
#         df = df.append(entity_groups_similarity)
#         n_dups = entity_groups_similarity.groupby(entity_var).apply(
#             lambda x: (x.similarity == 1).sum()).to_frame(name='n_dups').reset_index()
#         n_combs = entity_groups_similarity.groupby(entity_var).apply(
#             lambda x: len(x)).to_frame(name='n_combs').reset_index()
#         dup_rate = n_combs.merge(
#             n_dups, left_on=entity_var, right_on=entity_var, how='left')
#         dup_rate = dup_rate.agg(
#             {'n_combs': 'sum', 'n_dups': 'sum'}).to_frame().transpose()
#         dup_rate['dup_rate'] = (
#             1000000*dup_rate['n_dups'] / dup_rate['n_combs']).replace(np.inf, 0)
#         dup_rate['data_type'] = 'lab'
#         dup_rates_df = dup_rates_df.append(dup_rate)
#     else:
#         dup_rates_df = dup_rates_df.append(pd.DataFrame({'n_combs': [np.nan], 'n_dups': [
#                                            np.nan], 'dup_rate': [np.nan], 'data_type': 'lab; empty df'}))

#     # PLACEBO DUPLICATION RATES
#     for i in range(0, n_placebo_groups):
#         # try:
#         print(str(100*i/n_placebo_groups) + '%')
#         # Create the stratified placebo set for every placebo draw
#         if (strata_group != 'index'):
#             s_placebo_df = stratify_data(
#                 placebo_set_df, strata_group, strata_df[strata_group], strata_df['count'])
#         else:
#             s_placebo_df = placebo_set_df.sample(
#                 n=len(strata_df), replace=False)
#         if (len(s_placebo_df) > 1):
#             placebo_groups_similarity = similarity_combs_dmr_matrix(
#                 s_placebo_df, 'NPDES_PERMIT_ID', 'MONITORING_PERIOD_END_DATE')
#             placebo_groups_similarity = placebo_groups_similarity[
#                 placebo_groups_similarity['n_shared_params'] > 0]
#             placebo_groups_similarity['data_type'] = 'placebo'
#             df = df.append(placebo_groups_similarity)
#             dup_rates_df_placebo = pd.DataFrame({'n_dups': [len(placebo_groups_similarity[placebo_groups_similarity['similarity'] == 1])],
#                                                 'n_combs': [len(placebo_groups_similarity)]})
#             try:
#                 dup_rates_df_placebo['dup_rate'] = 1000000*len(
#                     placebo_groups_similarity[placebo_groups_similarity['similarity'] == 1])/len(placebo_groups_similarity)
#             except:
#                 dup_rates_df_placebo['dup_rate'] = np.nan
#             dup_rates_df_placebo['data_type'] = 'placebo'
#             dup_rates_df = dup_rates_df.append(dup_rates_df_placebo)
#         else:
#             dup_rates_df = dup_rates_df.append(pd.DataFrame({'n_combs': [np.nan], 'n_dups': [
#                                                np.nan], 'dup_rate': [np.nan], 'data_type': 'placebo; problem with particular strata'}))

#     # Identify entity
#     dup_rates_df['entity_name'] = entity

#     if return_rawdata == True:
#         return df, dup_rates_df
#     else:
#         return strata_df_full, dup_rates_df


# plots -----------------------------------------------------------------------
def entity_placebo_plot(df, title, save=False, save_dir='./', save_name='entity_placebo_plot.png'):
    dmrs = df[0]
    dmrs = dmrs[dmrs['count_placebo'].notna()]['count'].sum()
    df = df[1]
    df_entity = df[df['data_type'] != 'placebo']['dup_rate'].item()

    plt.style.use('seaborn-deep')

    fig = plt.figure()
    # plot histogram of distribution with entity highlighted
    plt.hist(df['dup_rate'], bins=len(df), color='#3498db')
    plt.axvline(x=df_entity, color='#e74c3c', linewidth=2)

    # add title
    plt.title(title)

    plt.suptitle('DMRs with placebo match(es) : ' + str(dmrs), size=10, y=.885)

    if save == True:
        fig.savefig(save_dir + save_name, dpi=500, transparent=False)
    return plt.show()

def db_connect(config):
    from urllib.parse import quote_plus

    with open(config['database_config'], 'r') as f:
        db_params = yaml.safe_load(f)
    if db_params.get('use_tunnel'):
        tunnel = sshtunnel.SSHTunnelForwarder(db_params['ssh_host'],
                    ssh_username=db_params['ssh_user'],
                    ssh_password=db_params['ssh_pass'],
                    remote_bind_address = (db_params['host'], db_params['port']),
                    local_bind_address=('localhost', db_params['local_port']),
                    ssh_port = db_params['ssh_port']
                )
        tunnel.start()

        conn = create_engine("postgresql+psycopg2://{sql_user}:{sql_pass}@0.0.0.0:{local_port}/{dbname}?sslmode=allow".format(
                sql_user=db_params['user'],
                sql_pass=quote_plus(db_params['pass']),
                local_port=db_params['local_port'],
                dbname=db_params['db']
            ))
    else:
        tunnel = None
        conn = create_engine("postgresql://{user}:{password}@{host}:{port}/{dbname}".format(
                host=db_params['host'],
                port=db_params['port'],
                dbname=db_params['db'],
                user=db_params['user'],
                password=quote_plus(db_params['pass'])
            ))
    
    return conn, tunnel