#!/usr/bin/env bash
# Run Airflow locally. No args = standalone (scheduler, UI, DB); else any airflow command.
export AIRFLOW_HOME="$HOME/airflow"
export AIRFLOW__CORE__DAGS_FOLDER="$(cd "$(dirname "$0")" && pwd)/dags"
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export PATH="$HOME/.local/share/uv/tools/apache-airflow/bin:$PATH"
exec airflow "${@:-standalone}"
