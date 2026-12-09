#!/usr/bin/env bash
# Start one ingestion run on ECS Fargate, in the default VPC with a public IP
# (no NAT gateway needed, which keeps it cheap).
set -euo pipefail
R=eu-north-1
VPC=$(aws ec2 describe-vpcs --region $R --filters Name=isDefault,Values=true \
  --query 'Vpcs[0].VpcId' --output text)
SUBNET=$(aws ec2 describe-subnets --region $R --filters Name=vpc-id,Values="$VPC" \
  --query 'Subnets[0].SubnetId' --output text)
SG=$(aws ec2 describe-security-groups --region $R \
  --filters Name=vpc-id,Values="$VPC" Name=group-name,Values=default \
  --query 'SecurityGroups[0].GroupId' --output text)
aws ecs run-task --region $R --cluster power-market \
  --task-definition power-market-ingestion --launch-type FARGATE \
  --network-configuration \
  "awsvpcConfiguration={subnets=[$SUBNET],securityGroups=[$SG],assignPublicIp=ENABLED}" \
  --query 'tasks[0].taskArn' --output text
