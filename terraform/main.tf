# =============================================================================
# EKS Cluster for Ollama + Gemma 4 (CPU) — Multi-Node Deployment
# Region: us-east-1 | 3 AZs | 3 Nodes
# =============================================================================

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.40"
    }
  }
}

provider "aws" {
  region = "us-east-1"
}

# ---- VPC (3 Availability Zones) ----
module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 5.5"

  name = "ollama-vpc"
  cidr = "10.0.0.0/16"

  azs             = ["us-east-1a", "us-east-1b", "us-east-1c"]
  private_subnets = ["10.0.1.0/24", "10.0.2.0/24", "10.0.3.0/24"]
  public_subnets  = ["10.0.101.0/24", "10.0.102.0/24", "10.0.103.0/24"]

  enable_nat_gateway   = true
  single_nat_gateway   = true
  enable_dns_hostnames = true

  public_subnet_tags = {
    "kubernetes.io/role/elb" = 1
  }
  private_subnet_tags = {
    "kubernetes.io/role/internal-elb" = 1
  }
}

# ---- EKS Cluster (Multi-Node) ----
module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 20.8"

  cluster_name    = "ollama-gemma4"
  cluster_version = "1.30"

  vpc_id     = module.vpc.vpc_id
  subnet_ids = module.vpc.private_subnets

  cluster_endpoint_public_access = true
  enable_irsa                    = true

  cluster_addons = {
    coredns              = { most_recent = true }
    kube-proxy           = { most_recent = true }
    vpc-cni              = { most_recent = true }
    aws-ebs-csi-driver   = { most_recent = true }
  }

  eks_managed_node_groups = {
    # Inference nodes — spread across 3 AZs
    inference = {
      instance_types = ["m5.2xlarge"]  # 8 vCPU, 32GB RAM per node
      capacity_type  = "ON_DEMAND"
      subnet_ids     = module.vpc.private_subnets

      min_size     = 3
      max_size     = 6
      desired_size = 3   # 3 nodes, one per AZ

      disk_size = 100

      labels = {
        role = "inference"
      }
    }
  }
}

# ---- Outputs ----
output "cluster_name" {
  value = module.eks.cluster_name
}

output "configure_kubectl" {
  value = "aws eks update-kubeconfig --name ollama-gemma4 --region us-east-1"
}

output "node_count" {
  value = "3 nodes (m5.2xlarge) across 3 AZs"
}
