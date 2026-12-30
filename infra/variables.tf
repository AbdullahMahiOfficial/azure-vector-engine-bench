variable "subscription_id" {
  type    = string
  default = "ddc187db-a597-4d69-94c4-a93755b8159e"
}

variable "location" {
  type    = string
  default = "swedencentral"
}

variable "rg_name" {
  type    = string
  default = "rg-vector-bench-sc"
}

variable "admin_cidr" {
  type        = string
  description = "Your public IP in CIDR format, e.g. 103.x.x.x/32"
}

variable "ssh_public_key_path" {
  type    = string
  default = "~/.ssh/id_ed25519.pub"
}

variable "server_vm_size" {
  type    = string
  default = "Standard_E48ds_v6" # ড্রাই-রানের জন্য Standard_E32ds_v6 ব্যবহার করতে পারো
}

variable "loadgen_vm_size" {
  type    = string
  default = "Standard_D16ds_v6"
}