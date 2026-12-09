#!/usr/bin/env bash
# Daily schedule (EventBridge Scheduler) that starts the ingestion task on ECS.
# Runs at 14:30 and 18:30 Berlin time: a second run catches zones published late.
# Optional: ./setup_schedule.sh test  -> also creates a one-off run in 3 minutes.
set -euo pipefail
R=eu-north-1
A=$(aws sts get-caller-identity --query Account --output text)
ROLE=power-market-scheduler
TD="arn:aws:ecs:$R:$A:task-definition/power-market-ingestion"

# 1. Role the scheduler wears: may only start our task and hand it its two roles.
aws iam get-role --role-name $ROLE >/dev/null 2>&1 ||
  aws iam create-role --role-name $ROLE --assume-role-policy-document \
  '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"scheduler.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
aws iam put-role-policy --role-name $ROLE --policy-name run-ingestion --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Effect\": \"Allow\", \"Action\": \"ecs:RunTask\", \"Resource\": \"$TD:*\"},
    {\"Effect\": \"Allow\", \"Action\": \"iam:PassRole\", \"Resource\": [
      \"arn:aws:iam::$A:role/power-market-ecs-execution\",
      \"arn:aws:iam::$A:role/power-market-ingestion-task\"]}
  ]}"
sleep 10  # let the new role become usable

# 2. Network: default VPC, public IP (no NAT gateway).
VPC=$(aws ec2 describe-vpcs --region $R --filters Name=isDefault,Values=true \
  --query 'Vpcs[0].VpcId' --output text)
SUBNET=$(aws ec2 describe-subnets --region $R --filters Name=vpc-id,Values="$VPC" \
  --query 'Subnets[0].SubnetId' --output text)
SG=$(aws ec2 describe-security-groups --region $R \
  --filters Name=vpc-id,Values="$VPC" Name=group-name,Values=default \
  --query 'SecurityGroups[0].GroupId' --output text)
TARGET="{\"Arn\": \"arn:aws:ecs:$R:$A:cluster/power-market\",
  \"RoleArn\": \"arn:aws:iam::$A:role/$ROLE\",
  \"EcsParameters\": {\"TaskDefinitionArn\": \"$TD\", \"LaunchType\": \"FARGATE\",
    \"NetworkConfiguration\": {\"awsvpcConfiguration\": {
      \"Subnets\": [\"$SUBNET\"], \"SecurityGroups\": [\"$SG\"],
      \"AssignPublicIp\": \"ENABLED\"}}},
  \"RetryPolicy\": {\"MaximumRetryAttempts\": 3, \"MaximumEventAgeInSeconds\": 3600}}"

# 3. The schedule itself (create, or update if it exists).
ACTION=create-schedule
aws scheduler get-schedule --name power-market-daily-ingestion --region $R \
  >/dev/null 2>&1 && ACTION=update-schedule
aws scheduler $ACTION --region $R --name power-market-daily-ingestion \
  --schedule-expression "cron(30 14,18 * * ? *)" \
  --schedule-expression-timezone Europe/Berlin \
  --flexible-time-window Mode=OFF --target "$TARGET" --query ScheduleArn --output text

# 4. Optional one-off test run in 3 minutes; it deletes itself afterwards.
if [ "${1:-}" = "test" ]; then
  AT=$(date -u -d '+3 min' +%Y-%m-%dT%H:%M:00)
  aws scheduler create-schedule --region $R --name power-market-test-$(date +%s) \
    --schedule-expression "at($AT)" --schedule-expression-timezone UTC \
    --action-after-completion DELETE \
    --flexible-time-window Mode=OFF --target "$TARGET" --query ScheduleArn --output text
  echo "test run scheduled for $AT UTC"
fi
