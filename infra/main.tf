resource "azurerm_resource_group" "rg" {
  name     = var.rg_name
  location = var.location
  tags = {
    project = "azure-vector-engine-bench"
    owner   = "mamun"
  }
}

resource "azurerm_virtual_network" "vnet" {
  name                = "vnet-vector-bench"
  address_space       = ["10.40.0.0/16"]
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
}

resource "azurerm_subnet" "subnet" {
  name                 = "snet-bench"
  resource_group_name  = azurerm_resource_group.rg.name
  virtual_network_name = azurerm_virtual_network.vnet.name
  address_prefixes     = ["10.40.1.0/24"]
}

resource "azurerm_network_security_group" "nsg_loadgen" {
  name                = "nsg-loadgen"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name

  security_rule {
    name                       = "Allow-SSH-Admin"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "22"
    source_address_prefix      = var.admin_cidr
    destination_address_prefix = "*"
  }
}

resource "azurerm_network_security_group" "nsg_server" {
  name                = "nsg-server-private"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name

  security_rule {
    name                       = "Allow-VNet-Bench"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_ranges    = ["22", "5432", "6333", "6334", "9100"]
    source_address_prefix      = "10.40.1.0/24"
    destination_address_prefix = "*"
  }
}

resource "azurerm_public_ip" "pip_loadgen" {
  name                = "pip-vector-loadgen"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  allocation_method   = "Static"
  sku                 = "Standard"
}

resource "azurerm_network_interface" "nic_loadgen" {
  name                = "nic-loadgen"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.subnet.id
    private_ip_address_allocation = "Static"
    private_ip_address            = "10.40.1.20"
    public_ip_address_id          = azurerm_public_ip.pip_loadgen.id
  }
}

resource "azurerm_network_interface" "nic_server" {
  name                = "nic-server"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.subnet.id
    private_ip_address_allocation = "Static"
    private_ip_address            = "10.40.1.10"
  }
}

resource "azurerm_network_interface_security_group_association" "assoc_loadgen" {
  network_interface_id      = azurerm_network_interface.nic_loadgen.id
  network_security_group_id = azurerm_network_security_group.nsg_loadgen.id
}

resource "azurerm_network_interface_security_group_association" "assoc_server" {
  network_interface_id      = azurerm_network_interface.nic_server.id
  network_security_group_id = azurerm_network_security_group.nsg_server.id
}

resource "azurerm_linux_virtual_machine" "server" {
  name                = "vm-vector-server"
  resource_group_name = azurerm_resource_group.rg.name
  location            = azurerm_resource_group.rg.location
  size                = var.server_vm_size
  admin_username      = "azureuser"
  network_interface_ids = [
    azurerm_network_interface.nic_server.id
  ]
  # Windows CRLF লাইন-এন্ডিং নিরাপদভাবে LF-এ কনভার্ট করে পাঠানো হচ্ছে
  custom_data = base64encode(replace(file("${path.module}/bootstrap.sh"), "\r\n", "\n"))

  admin_ssh_key {
    username   = "azureuser"
    public_key = file(pathexpand(var.ssh_public_key_path))
  }

  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "Premium_LRS"
    disk_size_gb         = 64
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "ubuntu-24_04-lts"
    sku       = "server"
    version   = "latest"
  }
}

resource "azurerm_linux_virtual_machine" "loadgen" {
  name                = "vm-vector-loadgen"
  resource_group_name = azurerm_resource_group.rg.name
  location            = azurerm_resource_group.rg.location
  size                = var.loadgen_vm_size
  admin_username      = "azureuser"
  network_interface_ids = [
    azurerm_network_interface.nic_loadgen.id
  ]
  custom_data = base64encode(replace(file("${path.module}/bootstrap.sh"), "\r\n", "\n"))

  admin_ssh_key {
    username   = "azureuser"
    public_key = file(pathexpand(var.ssh_public_key_path))
  }

  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "Premium_LRS"
    disk_size_gb         = 64
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "ubuntu-24_04-lts"
    sku       = "server"
    version   = "latest"
  }
}