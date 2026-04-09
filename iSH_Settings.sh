apk update
apk add python3

python3 --version

mkdir -p /mnt/kml_files
mount -t ios . /mnt/kml_files
ls -la /mnt/kml_files/simplify_kml.py

# 1. 安装 SSH 服务
apk add openssh
# 2. 生成主机密钥 (Host Key)
ssh-keygen -A
# 3. 设置 root 用户密码 (必须，用于 SSH 登录)
passwd

# 4. 允许 root 用户通过 SSH 登录
echo 'PermitRootLogin yes' >> /etc/ssh/sshd_config
# 5. 【关键】为非标准端口（解决 localhost 连接问题）
echo 'Port 2222' >> /etc/ssh/sshd_config
# 6. 启动 SSH 服务
/usr/sbin/sshd
# 7. 安装 openrc (Alpine Linux的服务管理器)
apk add openrc
# 8. 将 sshd 服务添加到默认运行级别 (让它开机自启)
rc-update add sshd
# 9. 启动 sshd 服务
service sshd start
