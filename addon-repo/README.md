# Open Controller Add-ons

Repositório de add-ons (apps) do Home Assistant para o projeto Open Controller.

> Add-ons são instalados pela loja de add-ons do Supervisor. O **Marketplace** do Home Assistant não instala apps — ele instala integrações, dashboards, temas e templates.

## Add-ons

- **[Fire TV Remote Bridge](firetv_remote/README.md)** — lê um Amazon Fire TV Voice Remote via hidraw e publica botões/conexão/bateria no HA por MQTT.

## Instalação do repositório

1. Publique **o conteúdo desta pasta** (`addon-repo`) como um repositório público separado no GitHub, com `repository.yaml` na raiz (ex.: `victorbillyph/OpenRemote-Addons`).
2. No Home Assistant: **Configurações → Add-ons → Loja de add-ons → ⋮ → Repositórios**.
3. Adicione a URL desse repositório de add-ons.
4. Instale o add-on desejado.

Para desenvolvimento local, copie a pasta do add-on para `/addons/` no HA OS.

## Licença

MIT.
