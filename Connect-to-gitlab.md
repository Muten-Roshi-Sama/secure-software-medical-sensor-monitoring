# How to Connect to gitlab :

Connect a ssh key
```bash
ssh-keygen -t ed25519 -C "your.email@student.kuleuven.be" -f ~/.ssh/id_ed25519_kuleuven
```

This creates two files:
- `~/.ssh/id_ed25519` – private key, never share this.
- `~/.ssh/id_ed25519.pub` – public key, this is what you paste into GitLab.

Copy the public key :
```bash
cat ~/.ssh/id_ed25519.pub

# Check key is valid locally
ssh-keygen -l -f ~/.ssh/id_ed25519_kuleuven.pub
```
And save it into Gitlab at (https://gitlab.kuleuven.be/-/user_settings/ssh_keys).


Test :
```bash
ssh -T git@gitlab.kuleuven.be
```

---
### Clone the repository
```bash
git config --local user.name "Your Name"
git config --local user.email "your.email@student.kuleuven.be"


git clone git@gitlab.kuleuven.be:groep-t/courses/secsoft/2627/9.git
```