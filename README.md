# ChurchTools for OpenLP

An add-on for [OpenLP](https://openlp.org) that turns the agenda of a ChurchTools event into a service, with its songs and
presentations. It only reads from ChurchTools.

![Import window](docs/import.png)

## Requirements

- OpenLP 3.1 (only tested on macOS). On other systems, the login token is not saved and PowerPoint files cannot be
  converted.
- A ChurchTools account that can view events, agendas, songs and event files
- PowerPoint, only if you want to convert PowerPoint files that are attached to events

## Install

1. Download this repository as a ZIP file (**Code > Download ZIP**) and unpack it, or clone it:

   ```bash
   git clone https://github.com/MegaAdragon/openlp-churchtools-sync.git
   ```

2. Quit OpenLP and install the add-on:
   - **macOS:** run `sh install.sh` in the downloaded folder, as the user who runs OpenLP.
   - **Other systems, or without the script:** copy the folder `plugin/churchtools` into OpenLP's plugin folder. Create the
     plugin folder if it does not exist.

     | System  | Plugin folder                                                |
     |---------|--------------------------------------------------------------|
     | macOS   | `~/Library/Application Support/openlp/Data/contrib/plugins`  |
     | Windows | `%APPDATA%\openlp\data\contrib\plugins`                      |
     | Linux   | `~/.local/share/openlp/contrib/plugins`                      |

3. Start OpenLP.

To update a clone on macOS, quit OpenLP and run `sh install.sh` again. It gets the newest version first. Otherwise download
the add-on again and repeat the steps above.

## Use

1. Open **Tools > Import from ChurchTools**.
2. The first time, enter your ChurchTools address and login token. You find the token in ChurchTools on your own person
   page, under **Permissions**. It is stored in the macOS keychain.
3. Pick an event, check the list and press **Import**.

- **Songs** are matched with your OpenLP songs by CCLI number, then by title. Green means matched, orange means you need
  to choose, red means that no song was found. Songs without a match are left out.
- **To choose or correct a song**, type a part of its OpenLP title in the row and pick it from the list. The next import
  remembers it, except for agenda items that have no song linked in ChurchTools.
- **Other agenda items** become empty placeholder slides, or slides with their title.
- **Presentations** go after the agenda item named in **Presentations go to**. They are only imported if you tick them.
  A ticked PowerPoint file is converted to PDF with PowerPoint. A window shows each step and any error, and you can try
  again, import without that file, or cancel. Attaching a PDF is safer.
- **The first conversion** needs a permission: macOS asks whether OpenLP may control PowerPoint. If you declined, switch on
  Microsoft PowerPoint under OpenLP in **System Settings > Privacy & Security > Automation**.
- **Recurring parts** are items that every service begins or ends with, such as a countdown or welcome slides. Add them to
  a service once, then select them under **Recurring parts**.

## License

Copyright 2026 Dominik Zipperle. Licensed under the [GNU General Public License](LICENSE), version 3 or later.
