#!/usr/bin/env bash
# One-time AWS setup to run the ingestion container on ECS Fargate (Stockholm).
# Safe to rerun: it skips what already exists.
set -euo pipefail
R=eu-north-1
A=$(aws sts get-caller-identity --query Account --output text)
BUCKET=power-market-bronze-$A
IMAGE=$A.dkr.ecr.$R.amazonaws.com/power-market-ingestion:v1
TRUST='{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ecs-tasks.amazonaws.com"},"Action":"sts:AssumeRole"}]}'

# 1. Execution role: lets ECS pull the image from ECR and write logs.
aws iam get-role --role-name power-market-ecs-execution >/dev/null 2>&1 ||
  aws iam create-role --role-name power-market-ecs-execution \
    --assume-role-policy-document "$TRUST" >/dev/null
aws iam attach-role-policy --role-name power-market-ecs-execution \
  --policy-arn arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy

# 2. Task role: what our code may do. Only list the bucket and read/write bronze.
aws iam get-role --role-name power-market-ingestion-task >/dev/null 2>&1 ||
  aws iam create-role --role-name power-market-ingestion-task \
    --assume-role-policy-document "$TRUST" >/dev/null
aws iam put-role-policy --role-name power-market-ingestion-task \
  --policy-name bronze-bucket --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Effect\": \"Allow\", \"Action\": [\"s3:PutObject\", \"s3:GetObject\"],
     \"Resource\": \"arn:aws:s3:::$BUCKET/bronze/*\"},
    {\"Effect\": \"Allow\", \"Action\": \"s3:ListBucket\",
     \"Resource\": \"arn:aws:s3:::$BUCKET\"}
  ]}"

# 3. Log group (kept 14 days) and cluster.
aws logs create-log-group --log-group-name /ecs/power-market-ingestion \
  --region $R 2>/dev/null || true
aws logs put-retention-policy --log-group-name /ecs/power-market-ingestion \
  --retention-in-days 14 --region $R
aws ecs create-cluster --cluster-name power-market --region $R >/dev/null

# 4. Task definition: 0.25 vCPU, 512 MB, Linux x86.
sleep 10  # new IAM roles need a few seconds before ECS can use them
aws ecs register-task-definition --region $R --family power-market-ingestion \
  --requires-compatibilities FARGATE --network-mode awsvpc --cpu 256 --memory 512 \
  --runtime-platform cpuArchitecture=X86_64,operatingSystemFamily=LINUX \
  --execution-role-arn "arn:aws:iam::$A:role/power-market-ecs-execution" \
  --task-role-arn "arn:aws:iam::$A:role/power-market-ingestion-task" \
  --container-definitions "[{
    \"name\": \"ingestion\", \"image\": \"$IMAGE\", \"essential\": true,
    \"environment\": [{\"name\": \"BUCKET\", \"value\": \"$BUCKET\"},
                      {\"name\": \"ZONES\", \"value\": \"DE-LU,FR,NL,BE\"}],
    \"logConfiguration\": {\"logDriver\": \"awslogs\", \"options\": {
      \"awslogs-group\": \"/ecs/power-market-ingestion\",
      \"awslogs-region\": \"$R\", \"awslogs-stream-prefix\": \"ingestion\"}}}]" \
  --query 'taskDefinition.taskDefinitionArn' --output text
