#!/bin/bash

set -e 
#this step of the pipeline does not have public data to support it
#echo "Pre-processing data for $1"
#Rscript scripts/pre_process.R $1

echo "Running duplication pipeline for $1"
sh scripts/run_duplicate_pipeline.sh $1
echo "Making tables and figures"
sh scripts/create_tables_and_figures.sh $1

echo "Done running $1"
