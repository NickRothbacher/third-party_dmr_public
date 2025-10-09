import pandas as pd
import plotly.graph_objects as go

import os, yaml

from pathlib import Path
from argparse import ArgumentParser

def main(configs):
    OUT_DIR = os.path.join(configs['output_directory'],'summary_statistics')
    coded_users_df = pd.read_csv(os.path.join(configs['output_directory'], 'netdmr_users_coded.csv'))
    coded_users_df['single_permit'] = coded_users_df['n_permits'] ==1
    
    #first split: single vs multi-permit
    single_permit_users = coded_users_df['single_permit'].value_counts()[True]
    multi_permit_users = coded_users_df['single_permit'].value_counts()[False]

    #single-permit coded classifications
    single_permit_3p = coded_users_df[(coded_users_df['single_permit'])&(coded_users_df['identification_source']!='Uncoded single-permit user')]['is_3p'].value_counts(dropna=False)['y']
    single_permit_1p = coded_users_df[(coded_users_df['single_permit'])&(coded_users_df['identification_source']!='Uncoded single-permit user')]['is_3p'].value_counts(dropna=False)['n']

    #multi-permit classifications
    multi_permit_1p = coded_users_df[(~coded_users_df['single_permit'])&(coded_users_df['identification_source']!='Uncoded single-permit user')]['is_3p'].value_counts(dropna=False)['n']
    multi_permit_3p = coded_users_df[(~coded_users_df['single_permit'])&(coded_users_df['identification_source']!='Uncoded single-permit user')]['is_3p'].value_counts(dropna=False)['y']
    #multi-permit users we couldn't code
    multi_permit_u = coded_users_df[(~coded_users_df['single_permit'])&(coded_users_df['identification_source']!='Uncoded single-permit user')].shape[0] - multi_permit_1p - multi_permit_3p
    
    #single-permit users we assume as first-parties
    single_permit_assumed = coded_users_df[(~coded_users_df['single_permit'])&(coded_users_df['identification_source']=='Uncoded single-permit user')].shape[0]

    fig = go.Figure(data=[go.Sankey(
        arrangement='snap',
        node= dict(
        pad = 25,
        thickness = 25,
        line = dict(color = "black", width = 0.5),
        label = [f"Net DMR Users <br>({coded_users_df.shape[0]:,} users)",
                f"Multiple Permits <br>({multi_permit_users:,} users)",
                f"Single Permit <br>({single_permit_users:,} users)", 
                f"Coded Third-party <br>({multi_permit_3p:,} users)",
                f"Coded First-party<br> ({multi_permit_1p:,} users)", 
                f"Coded First-party<br> ({single_permit_1p:,}users)", 
                f"Assumed First-party <br>({single_permit_assumed:,} users)",
                f"Coded Third-party <br>({single_permit_3p:,} users)",
                f"Unable to determine <br>({multi_permit_u:,} users)",],
        color = ["#636363", "#636363", "#636363", "#dd8452","#1f78b4", "#1f78b4", "#a6cee3", "#dd8452", "#7f7f7f"],
        x=[0, 0.3, 0.3, 0.75, 0.75, 0.75, 0.75, 0.75, 0.75],
        y=[0, 0.2, 0.65, 0.01, 0.1, 0.45, 0.5, 0.7, 0.25],
        )
    ,
        link = dict(
        source = [0, 0, 1, 1, 2, 2, 2, 1], # indices correspond to labels, eg A1, A2, A1, B1, ...
        target = [1, 2, 3, 4, 5, 6, 7, 8],
        value = [multi_permit_users, single_permit_users, 
                 multi_permit_3p, multi_permit_1p, 
                 single_permit_1p, single_permit_assumed, single_permit_3p, multi_permit_u],
        color="gainsboro"
    ))])

    fig.update_layout(font_size=10,
                    width = 800)
    fig.write_image(os.path.join(OUT_DIR, "user_label_sankey.png"), scale=2)

if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('config_file', default=None)
    args = parser.parse_args()

    with open(args.config_file, 'r') as file:
        configs = yaml.safe_load(file)
    main(configs)
