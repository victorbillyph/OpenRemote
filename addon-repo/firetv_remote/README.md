# Fire TV Remote Bridge

Add-on do Home Assistant OS que lê um **Amazon Fire TV Voice Remote** (BLE HID over GATT) diretamente do nó `/dev/hidraw*` do kernel e publica no Home Assistant via **MQTT Discovery**:

- **Botões** como entidade `event` (`power`, `home`, `back`, `dpad_up`, `netflix` etc.).
- **Conexão** (binário `connectivity`).
- **Bateria** (se o BlueZ expuser `Battery1`; muitos Fire TV remotes **não** expõem).

> **Isto é um add-on (app), não uma integração do Marketplace.** O Marketplace instala integrações, dashboards, temas e templates — **não instala apps**. Add-ons são instalados pela loja de add-ons do Supervisor (repositório customizado). O Marketplace não substitui isso.

## Por que não é uma integração normal?

O Fire TV remote usa **HID over GATT** (`0x1812`), mas no Linux o **plugin de input do BlueZ** reivindica o serviço HID e cria o nó `/dev/hidrawN`. Um cliente GATT em userspace (como `bleak`, usado por integrações) não consegue se inscrever nos relatórios: o BlueZ responde `Operation Not Authorized` e o endereço LE Privacy gira. O caminho que funciona é ler o **hidraw** do host — e o Core do HA não tem acesso a `/dev/hidraw` no HA OS. Por isso: add-on.

## Requisitos

- Home Assistant OS com adaptador Bluetooth funcionando.
- Broker MQTT (o add-on oficial **Mosquitto** serve).
- Fire TV Voice Remote (testado em **Stick 4K** e **Lite**).
- O controle só pode estar pareado com **um** host por vez: pareá-lo aqui **desfaz o pareamento com a Fire TV**.

## Instalação (repositório customizado)

1. Publique a pasta `addon-repo` deste projeto como um repositório público no GitHub (com `repository.yaml` na raiz).
2. No Home Assistant: **Configurações → Add-ons → Loja de add-ons → ⋮ → Repositórios**.
3. Adicione a URL do repositório.
4. Instale **Fire TV Remote Bridge** e inicie.

Para testar localmente, copie a pasta `firetv_remote` para `/addons/` no HA OS (Samba/SSH) e instale como add-on local.

## Pareamento

1. No add-on, deixe `remote_mac` vazio.
2. Coloque o controle em modo de pareamento: **segure Home por ~10 s** (esses controles não têm LED; continue segurando).
3. Inicie/reinicie o add-on. Ele escaneia, pareia (`Just Works`), confia e conecta.
4. O MAC é salvo em `/data/state.json` para os próximos starts.

Se o pareamento falhar, pareie manualmente no host (SSH/console do HA OS) e informe o MAC em `remote_mac`:

```sh
bluetoothctl
agent on
default-agent
scan on
# segure Home ~10s e anote o MAC do "Amazon Remote"/"AR"
pair AA:BB:CC:DD:EE:FF
trust AA:BB:CC:DD:EE:FF
connect AA:BB:CC:DD:EE:FF
```

## Opções

| Opção | Padrão | Descrição |
| --- | --- | --- |
| `mqtt_host` | `core-mosquitto` | Host do broker MQTT |
| `mqtt_port` | `1883` | Porta do broker |
| `mqtt_username` | vazio | Usuário MQTT (opcional) |
| `mqtt_password` | vazio | Senha MQTT (opcional) |
| `discovery_prefix` | `homeassistant` | Prefixo do MQTT Discovery |
| `remote_mac` | vazio | MAC do controle (vazio = escanear/parear) |
| `hidraw_path` | vazio | Força um `/dev/hidrawN` específico |
| `debug` | `false` | Log detalhado (mostra cada relatório) |

## Entidades criadas (MQTT Discovery)

- `event.fire_tv_remote_XXXXX_button` — botões.
- `binary_sensor.fire_tv_remote_XXXXX_connected` — conexão.
- `sensor.fire_tv_remote_XXXXX_battery` — bateria (quando disponível).

Exemplo de automação:

```yaml
triggers:
  - trigger: state
    entity_id: event.fire_tv_remote_abcde_button
    attribute: event_type
    to: netflix
actions:
  - action: media_player.turn_on
    target:
      entity_id: media_player.sala
```

## Como funciona

- `bluetoothctl` (via D-Bus do host, `host_dbus: true`) pareia/consulta o controle.
- O add-on localiza o hidraw pelo `HID_UNIQ` do `/sys/class/hidraw/*/device/uevent`.
- Lê relatórios com `select`/`os.read` e decodifica:
  - `0x01` → teclado (d-pad/select/back)
  - `0x02` → consumer (home, volume, mute, play/pause, power…)
  - `0xEF` → atalhos de apps (prime, netflix, disney+, peacock)
- Publica MQTT Discovery e eventos.

## Limitações

- **Sem áudio/voz**: o microfone do controle (Opus sobre HID) não é tratado.
- **Bateria**: depende do BlueZ expor `Battery1`; no Fire TV remote normalmente **não** aparece.
- **Atalhos de apps**: os códigos `0xA1..0xA4` são fixos, mas o app impresso varia por SKU (ex.: Peacock vs Hulu).
- **Sono profundo**: o controle dorme e só acorda ao apertar uma tecla; a primeira tecla pode se perder.
- **Um host por vez**: parear no HA quebra o pareamento com a Fire TV.
- **Acesso total**: o add-on usa `full_access: true` e `host_dbus: true` para ver `/dev/hidraw` e falar com o BlueZ do host. Isso dá muito poder ao container — instale apenas código que você confia.
- Se `/dev/hidraw` não aparecer, pressione uma tecla para acordar o controle e reinicie o add-on; ou informe `hidraw_path` manualmente.

## Diagnóstico

Ative `debug: true` e veja o log do add-on. Ele mostra:

- dispositivos encontrados no scan;
- MAC usado;
- cada relatório bruto (`Report 02:E9` etc.);
- erros de hidraw.

Se o log mostrar relatórios mas os botões saírem como `unknown`, envie o log: o mapa pode precisar de ajuste para o seu modelo.
