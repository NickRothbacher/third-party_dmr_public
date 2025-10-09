"""
Intercoder Agreement
Sets up spreadsheets for intercoder agreement, then (using the completed versions of those spreadsheets) calculates intercoder agreement between undergrads (treated collectively as a single coder), Maggie, and Nic.

Authors: Maggie Hilderbran, Nic Rothbacher

"""

import matplotlib.pyplot as plt
import seaborn as sns
import os
import numpy as np
import pandas as pd
import statsmodels.stats.inter_rater as ir
import scipy
import yaml
from pathlib import Path
from IPython.display import clear_output
from utils import *
from argparse import ArgumentParser


parser = ArgumentParser()
parser.add_argument('config_file', default=None)
args = parser.parse_args()
# read in configured parameters
with open(args.config_file, 'r') as file:
    configs = yaml.safe_load(file)

STATES = configs['states']
PROJECT_DIR = os.path.expanduser(Path(configs['project_directory']))  # expands '~' in path if necessary
OUT_DIR = os.path.join(configs['output_directory'],'summary_statistics')

# if the directory for the results doesn't exist, create it
if not os.path.exists(OUT_DIR):
        os.makedirs(OUT_DIR)

#read in coding from undergrads
# coding for all users by undergrads, combined/processed so that it's our "synthetic undergrad"
coding_UG = pd.read_csv(Path(configs['shared_data_directory']) / 'intercoder_agreement' / 'netdmr_users_coded_syntheticUG.csv', low_memory=False)

# drop users identified by single-permit assumption, since these weren't actually coded at all
coding_UG = coding_UG[coding_UG['identification_source'] != 'Uncoded single-permit user']
# also dropping single-permit users, since these weren't actually coded (their coding comes from coding of multi-permit users)
coding_UG = coding_UG[coding_UG['n_permits'] > 1]
#same sample that Nic & Maggie coded
coding_UG_sample = coding_UG.sample(n=200, random_state=3236345667)  # if anyone's curious, the seed is the Q Continuum's phone number (lol)

#Read in coding from Nic & Maggie, then combine it with the UG coding for comparison.
# sample of users coded independently by Maggie
coding_Maggie = pd.read_excel(Path(configs['shared_data_directory']) / 'intercoder_agreement' / 'netdmr_users_coded_sample_Maggie.xlsx', engine='openpyxl')
# sample of users coded independently by Nic
coding_Nic = pd.read_excel(Path(configs['shared_data_directory']) / 'intercoder_agreement' / 'netdmr_users_coded_sample_Nic.xlsx', engine='openpyxl')

#Calculate intercoder agreement.
# merge coding from UGs, Maggie, & Nic as columns next to each other
coding_UG_sample.rename(columns={'is_3p': 'UG'}, inplace=True)
coding_Maggie.rename(columns={'is_3p': 'Maggie'}, inplace=True)
coding_Nic.rename(columns={'is_3p': 'Nic'}, inplace=True)
codings = pd.merge(coding_UG_sample, coding_Maggie, on='USER_ID')
codings = pd.merge(codings, coding_Nic, on='USER_ID')
codings = codings[['UG', 'Maggie', 'Nic']]

# get data into format for intercoder agreement calculations

# first, need to convert categories into integers (to use this particular statsmodels package)
codings = codings.replace('n', 0)
codings = codings.replace('y', 1)
codings = codings.replace('u', 2)  # we'll combine 'unsure', and 'flag' into the same category (the point is just that they're unidentifiable)
codings = codings.replace('f', 2)

# now, aggregate codings into the right format for the statsmodels calculations
codings_aggregated, categories = ir.aggregate_raters(codings.to_numpy())

# calculate Fleiss' kappa for intercoder agreement
kappa = ir.fleiss_kappa(codings_aggregated)

print('Intercoder agreement on lab codings: ', str(round(kappa, 4)))

with open(Path(OUT_DIR)/'fleiss_kappa.txt', 'w') as f:
      f.write(f'Fleiss kappa for user coding: {kappa}')
