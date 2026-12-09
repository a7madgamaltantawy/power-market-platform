#!/usr/bin/env bash
# Run dbt on ECS Fargate against Athena, scheduled 30 minutes after each ingestion.
# Safe to rerun.
set -euo pipefail
R=eu-north-1
A=$(aws sts get-caller-identity --query Account --output text)
B=power-market-bronze-$A
IMAGE=$A.dkr.ecr.$R.amazonaws.com/power-market-dbt:v1
TD="arn:aws:ecs:$R:$A:task-definition/power-market-dbt"
TRUST='{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ecs-tasks.amazonaws.com"},"Action":"sts:AssumeRole"}]}'

# 1. Task role for dbt: run Athena queries, use the Glue catalog, read bronze,
#    write the warehouse tables and Athena results. Nothing else.
aws iam get-role --role-name power-market-dbt-task >/dev/null 2>&1 ||
  aws iam create-role --role-name power-market-dbt-task \
    --assume-role-policy-document "$TRUST" >/dev/null
aws iam attach-role-policy --role-name power-market-dbt-task \
  --policy-arn arn:aws:iam::aws:policy/AmazonAthenaFullAccess
aws iam put-role-policy --role-name power-market-dbt-task --policy-name bucket \
  --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Effect\": \"Allow\", \"Action\": [\"s3:ListBucket\", \"s3:GetBucketLocation\"],
     \"Resource\": \"arn:aws:s3:::$B\"},
    {\"Effect\": \"Allow\", \"Action\": \"s3:GetObject\",
     \"Resource\": \"arn:aws:s3:::$B/bronze/*\"},
    {\"Effect\": \"Allow\", \"Action\": [\"s3:GetObject\", \"s3:PutObject\",
      \"s3:DeleteObject\", \"s3:AbortMultipartUpload\"],
     \"Resource\": [\"arn:aws:s3:::$B/warehouse/*\", \"arn:aws:s3:::$B/athena-results/*\"]}
  ]}"

# 2. Logs and task definition (0.5 vCPU, 1 GB: dbt needs a bit more than ingestion).
aws logs create-log-group --log-group-name /ecs/power-market-dbt \
  --region $R 2>/dev/null || true
aws logs put-retention-policy --log-group-name /ecs/power-market-dbt \
  --retention-in-days 14 --region $R
sleep 10
aws ecs register-task-definition --region $R --family power-market-dbt \
  --requires-compatibilities FARGATE --network-mode awsvpc --cpu 512 --memory 1024 \
  --runtime-platform cpuArchitecture=X86_64,operatingSystemFamily=LINUX \
  --execution-role-arn "arn:aws:iam::$A:role/power-market-ecs-execution" \
  --task-role-arn "arn:aws:iam::$A:role/power-market-dbt-task" \
  --container-definitions "[{
    \"name\": \"dbt\", \"image\": \"$IMAGE\", \"essential\": true,
    \"logConfiguration\": {\"logDriver\": \"awslogs\", \"options\": {
      \"awslogs-group\": \"/ecs/power-market-dbt\",
      \"awslogs-region\": \"$R\", \"awslogs-stream-prefix\": \"dbt\"}}}]" \
  --query 'taskDefinition.taskDefinitionArn' --output text

# 3. Let the scheduler role also start this task and pass its role.
aws iam put-role-policy --role-name power-market-scheduler --policy-name run-dbt \
  --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Effect\": \"Allow\", \"Action\": \"ecs:RunTask\", \"Resource\": \"$TD:*\"},
    {\"Effect\": \"Allow\", \"Action\": \"iam:PassRole\",
     \"Resource\": \"arn:aws:iam::$A:role/power-market-dbt-task\"}
  ]}"
sleep 10

# 4. Schedule: 15:00 and 19:00 Berlin, 30 minutes after each ingestion run.
VPC=$(aws ec2 describe-vpcs --region $R --filters Name=isDefault,Values=true \
  --query 'Vpcs[0].VpcId' --output text)
SUBNET=$(aws ec2 describe-subnets --region $R --filters Name=vpc-id,Values="$VPC" \
  --query 'Subnets[0].SubnetId' --output text)
SG=$(aws ec2 describe-security-groups --region $R \
  --filters Name=vpc-id,Values="$VPC" Name=group-name,Values=default \
  --query 'SecurityGroups[0].GroupId' --output text)
TARGET="{\"Arn\": \"arn:aws:ecs:$R:$A:cluster/power-market\",
  \"RoleArn\": \"arn:aws:iam::$A:role/power-market-scheduler\",
  \"EcsParameters\": {\"TaskDefinitionArn\": \"$TD\", \"LaunchType\": \"FARGATE\",
    \"NetworkConfiguration\": {\"awsvpcConfiguration\": {
      \"Subnets\": [\"$SUBNET\"], \"SecurityGroups\": [\"$SG\"],
      \"AssignPublicIp\": \"ENABLED\"}}},
  \"RetryPolicy\": {\"MaximumRetryAttempts\": 3, \"MaximumEventAgeInSeconds\": 3600}}"
ACTION=create-schedule
aws scheduler get-schedule --name power-market-daily-dbt --region $R \
  >/dev/null 2>&1 && ACTION=update-schedule
aws scheduler $ACTION --region $R --name power-market-daily-dbt \
  --schedule-expression "cron(0 15,19 * * ? *)" \
  --schedule-expression-timezone Europe/Berlin \
  --flexible-time-window Mode=OFF --target "$TARGET" --query ScheduleArn --output text
