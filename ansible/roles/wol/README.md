# wol

`wake-gpu-server` sends the Wake-on-LAN packet to the machine in `wol_target_mac`.

The job scheduler runs in a container, and broadcasts do not leave its network. Instead of giving it the network
of the host, it touches `/run/homelab-wake/request`. `homelab-wake.path` notices that, removes the file and runs
`wake-gpu-server`. The directory is a tiny file system of its own, so that a container cannot fill `/run`. The most that
somebody can do with it is wake the GPU server, once every three seconds.
