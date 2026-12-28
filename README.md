# ChurchTools for OpenLP

An add-on for [OpenLP](https://openlp.org) that turns the agenda of a ChurchTools event into a service, with its songs and
presentations. It only reads from ChurchTools.

![Import window](docs/import.png)

## Requirements

- OpenLP 3.1 on macOS
- A ChurchTools account that can view events, agendas, songs and event files
- PowerPoint, only if you attach PowerPoint files to events

## Install

1. Quit OpenLP.
2. Copy `plugin/churchtools` into `~/Library/Application Support/openlp/Data/contrib/plugins/`. Create the folder if it
   does not exist.
3. Start OpenLP.

## Use

1. Open **Tools > Import from ChurchTools**.
2. The first time, enter your ChurchTools address and login token. You find the token in ChurchTools on your own person
   page, under **Permissions**. It is stored in the macOS keychain.
3. Pick an event, check the list and press **Import**.

- **Songs** are matched with your OpenLP songs by CCLI number, then by title. Songs that are not in OpenLP are left out.
  Green means matched, orange means you need to pick a version, red means there is no such song in OpenLP.
- **Other agenda items** become empty placeholder slides, or slides with their title.
- **Presentations** go after the agenda item named in **Presentations go to**. PowerPoint files are converted to PDF.
- **Recurring parts** are items that every service begins or ends with, such as a countdown or welcome slides. Add them to
  a service once, then select them under **Recurring parts**.
