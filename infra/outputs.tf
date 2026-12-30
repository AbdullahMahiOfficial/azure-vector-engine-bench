output "loadgen_public_ip" {
  value = azurerm_public_ip.pip_loadgen.ip_address
}

output "server_private_ip" {
  value = azurerm_network_interface.nic_server.private_ip_address
}