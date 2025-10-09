#!/bin/bash

set -e 
echo "creating summary statistics"
python3 scripts/python/0_2_intercoder_agreement.py $1
python3 scripts/python/0_3_user_labeling_sankey.py $1
python3 scripts/python/1_3_summary_statisitics.py $1
python3 scripts/python/1_4_flowchart_tables_byorigin.py $1
python3 scripts/python/1_5_netdmr_metadata_coverage_stats.py $1

echo "creating results tables and figures"
python3 scripts/python/3_1_similarity_distribution_plots_psql.py $1
python3 scripts/python/3_2_duplicate_examples.py $1
python3 scripts/python/3_3_similarity_threshold_analysis.py $1
python3 scripts/python/3_4_table_generator.py $1
python3 scripts/python/3_5_duplication_linear_regression.py $1
python3 scripts/python/3_6_labs_with_duplicating_permit.py $1
python3 scripts/python/3_7_pair_filter_sensitivity_analysis.py $1