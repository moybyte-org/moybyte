# a shell on another machine (moy_sh_ssh.c); this console builds no SSH client,
# so after the usage it says so before asking a password
ssh; echo bad=$?
ssh host.lan; echo bad=$?
ssh @host.lan; echo bad=$?
ssh moy@; echo bad=$?
ssh -p 22 moy@a.lan moy@b.lan; echo bad=$?
ssh moy@router.lan; echo none=$?
ssh -p 2222 moy@router.lan:22; echo none=$?
