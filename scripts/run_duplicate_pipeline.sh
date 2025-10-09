#!/bin/bash

set -e 
echo "Creating sql tables for $1"
python3 scripts/python/2_1_create_sql_tables.py $1
python3 scripts/python/2_2_statistics_tables.py $1
echo "Calculating similarity scores for $1"
python3 scripts/python/2_3_rowapproach_similarity_score_calculation_psql.py $1
