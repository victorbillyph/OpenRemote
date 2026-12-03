# Open Controller

Integração customizada para o Home Assistant que conecta **controles/remotes Bluetooth (BLE HID)** e expõe:

- **Botões/teclas** como uma entidade `event` (com mapeamento configurável).
- **Bateria** (quando o controle expõe o Battery Service `0x180F`).
- **Estado de conexão** (conexão GATT ativa).
- **Intensidade do sinal** (RSSI) e **última vez visto**.
- **Diagnóstico** com os serviços e características GATT que o controle expõe.

> ⚠️ **Aviso do Marketplace**: o Marketplace do Home Assistant é oficial, mas o conteúdo publicado nele é **feito pela comunidade** e não é testado, auditado ou suportado pelo projeto Home Assistant. Instale por sua conta e risco. Esta integração é um **scaffold em alpha**.

> 🚨 **Fire TV Remote — leia isto**: esta integração **não funciona** com o Fire TV remote no HA OS. O BlueZ reivindica o serviço HID over GATT (o kernel cria `/dev/hidraw*`) e o Core do HA não tem acesso a esse nó; além disso, o controle usa LE Privacy (endereço rotativo) e não anuncia enquanto conectado, então `bleak` não consegue se inscrever nos relatórios. Para Fire TV, use o add-on em [`addon-repo/firetv_remote`](addon-repo/firetv_remote/README.md) (distribuído por repositório de add-ons, não pelo Marketplace).

---

## Requisitos

- Home Assistant **2026.11 ou superior** (Marketplace nativo; no HACS antigo também funciona).
- **Home Assistant OS** (recomendado) com o adaptador Bluetooth configurado.
- Um controle/remote **BLE** que exponha HID over GATT (`0x1812`).

## Instalação via Marketplace

1. O repositório público é `https://github.com/victorbillyph/OpenRemote`.
2. No Home Assistant: **Configurações → Marketplace → Add from link**.
3. Informe `https://github.com/victorbillyph/OpenRemote` (ou `victorbillyph/OpenRemote`).
4. Instale, reinicie o Home Assistant se solicitado.
6. Vá em **Configurações → Dispositivos e serviços → Adicionar integração → Open Controller**.

### Instalação manual (desenvolvimento)

Copie a pasta `custom_components/open_controller` para `config/custom_components/` do seu Home Assistant e reinicie.

## Configuração

### Descoberta automática

Quando um controle BLE anuncia o serviço HID (`0x1812`), o Home Assistant mostra um card de descoberta. Basta confirmar.

### Manual

Se o controle não for descoberto, adicione informando o **endereço MAC** (formato `AA:BB:CC:DD:EE:FF`).

> O controle precisa estar **pareável/visível** para o adaptador Bluetooth do HA. Se ele estiver conectado à TV, ele não anuncia e o HA não consegue alcançá-lo.

## Entidades criadas

| Entidade | Descrição |
| --- | --- |
| `binary_sensor.*_connected` | Conexão GATT ativa com o HA |
| `sensor.*_battery` | Bateria em % (se o controle expuser `0x2A19`) |
| `sensor.*_rssi` | Intensidade do sinal em dBm |
| `sensor.*_last_seen` | Último anúncio/report recebido |
| `event.*_button` | Pressionamentos de tecla |

## Descobrir os códigos das teclas

O scaffold não chuta os códigos do seu controle: ele mostra o **relatório bruto** para você mapear.

1. Ative o log de depuração da integração (página da integração → **Ativar log de depuração**), ou em `configuration.yaml`:

   ```yaml
   logger:
     logs:
       custom_components.open_controller: debug
   ```

2. Pressione uma tecla do controle e observe no log:

   ```
   HID report from AA:BB:CC:DD:EE:FF: 0400 (raw)
   ```

3. Abra as **opções** da integração e cole o mapeamento:

   ```json
   {
     "0400": "power",
     "0401": "home",
     "0402": "back"
   }
   ```

4. Salve. A integração recarrega e a entidade `event` passa a disparar `power`, `home`, `back` etc. Relatórios não mapeados continuam como `raw`.

### Exemplo de automação

```yaml
triggers:
  - trigger: state
    entity_id: event.open_controller_botao
    attribute: event_type
    to: power
actions:
  - action: light.toggle
    target:
      entity_id: light.sala
```

## Limitações conhecidas (importante)

- **Fire TV Remote**: **não use esta integração**. O controle é BLE HID, mas o plugin de input do BlueZ toma conta do serviço e o Core do HA não acessa `/dev/hidraw`. O caminho que funciona é o add-on [`addon-repo/firetv_remote`](addon-repo/firetv_remote/README.md), que lê o hidraw e publica via MQTT. Esta integração continua útil para outros dispositivos BLE HID que não sejam reivindicados pelo kernel.
- **Bluetooth clássico (HID clássico)**: esta integração cobre **BLE (GATT)**. Controles que só falam HID clássico não aparecem aqui; nesse caso o caminho é ler `/dev/input` no host (add-on separado), o que uma integração Python pura no HA Core não faz.
- **Bonding/pareamento**: alguns remotes exigem *bonding* para liberar as características HID. A integração tenta `pair()` automaticamente, mas se o dispositivo exigir interação (PIN/confirmação) pode ser necessário parear no nível do sistema operacional.
- **Sono profundo**: remotes BLE dormem e só anunciam ao apertar uma tecla. A primeira tecla pode se perder enquanto a conexão é estabelecida.
- **Conexão persistente**: manter uma conexão GATT ativa pode impedir o controle de ser usado com a TV e/ou consumir mais bateria. Use um controle dedicado ao HA.
- **Bateria**: muitos remotes de TV **não expõem** o Battery Service; nesse caso o sensor fica `unknown`.
- **`connectable`**: o HA só vê anúncios de dispositivos conectáveis; se o controle estiver pareado/ocupado em outro host, ele fica invisível.

## Diagnóstico

Na página da integração, use **Baixar diagnóstico** para ver:

- Estado de conexão, RSSI, bateria e último relatório.
- Lista de serviços/características GATT (quando conectado).
- Mapeamento de botões atual.

Isso ajuda a identificar se o controle realmente expõe HID (`0x1812`) e Battery (`0x180F`).

## Roadmap

- [ ] Perfis prontos por modelo (Fire TV, Roku, Apple TV, Android TV etc.).
- [ ] Leitura do **HID Report Map** (`0x2A4B`) para decodificar relatórios automaticamente.
- [ ] Opção para filtrar relatórios de analógico/streaming.
- [ ] Suporte a HID clássico via add-on opcional.
- [ ] Testes automatizados e quality scale para eventual PR no core.

## Licença

MIT. Veja [LICENSE](LICENSE).
