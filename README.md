# Player Linker for Fantrax (Chrome Extension)

This extension adds links to Fangraphs, Baseball Savant, Baseball-Reference and (for prospects) Prospect Savant directly next to player names on Fantrax roster pages.

## Features
- **Link button**: A small link icon sits next to each player name. Hover over it (or tab to it) and the site logos pop out over the row, so long names never push them into the Age column.
- **Green FanGraphs Logo**: Links to the player's Fangraphs page.
- **Teal MLB Logo**: Links to the player's Baseball Savant page.
- **Red Pennant**: Links to the player's Baseball-Reference page (minor league register page for prospects).
- **"PS" Baseball**: Links to the player's Prospect Savant page (minor league Statcast data). Only shown for players who still have rookie eligibility.
- Automatically handles name variations and dynamic page updates.
- Hides Fantrax's ad boxes (banners, side ads and the video ad).

## Versions
Version 1.0 is the first Chrome Web Store release. The 5.x and earlier numbers in the Git history were personal versions from before publishing.

## Installation
1. Open Google Chrome.
2. Navigate to `chrome://extensions/`.
3. Enable **Developer mode** in the top right corner.
4. Click **Load unpacked**.
5. Select the `fantrax-extension` folder in this project directory.

## How the player list stays current

GitHub rebuilds `data/player_map.csv` every day with `scripts/refresh_players.py` (see `.github/workflows/refresh-players.yml`). Everyone's extension downloads the new list within 6 hours. Nothing has to run on your computer.

- **Players and Fantrax IDs** come from Fantrax's full player list.
- **MLB IDs** come from MLB's stats site, matched on name, organization and pitcher/hitter. They drive the Baseball Savant, Baseball-Reference and Prospect Savant links.
- **Fangraphs IDs** come from Fangraphs' stat tables, which list the MLB ID next to their own. These refresh once a week.
- If the script can't tell which of several same-name players is meant, it leaves the ID blank and the extension shows a Fangraphs name search.
- If a rebuild looks wrong (for example, many players vanish), the old list stays. GitHub then opens an issue titled "Player list refresh needs attention", which emails you.

**Setup:** the refresh needs a Fantrax API key saved as a repository secret named `FANTRAX_API_KEY` (Settings > Secrets and variables > Actions). Never put the key in a file here, because this repository is public.

**Refresh now:** Actions tab > Refresh player list > Run workflow.

**Fix one player's Fangraphs link:** add the player to `data/fangraphs_id_fixes.csv`. It is used when Fangraphs' own tables don't have the player.

## Cloud Hosting (GitHub)

The extension is configured to pull data from **GitHub Cloud**. When you push data updates to GitHub, all extension users see the changes automatically.

### GitHub Repo Connection
If you haven't linked this folder to GitHub yet:
1. Create a repository on GitHub named `Fantrax-MLB-Extension`.
2. Run this command once in your terminal:
   `git remote add origin https://github.com/greggmorris22/Fantrax-MLB-Extension.git`

## Files
- `manifest.json`: Extension configuration.
- `content.js`: Main logic for detecting players and injecting links.
- `styles.css`: Styling for the link circles.
- `data/player_map.csv`: The current local copy of player data.
- `scripts/refresh_players.py`: Rebuilds the player list. `scripts/check_links.py` tests a few links after each rebuild.
- `tests/`: Checks for the player matching rules.
- `popup.html` and `popup.js`: Extension popup for status (how many players are loaded), legend and version number.
- `PRIVACY.md`: Privacy policy linked from the Chrome Web Store listing.
- `docs/chrome_web_store_listing.md`: Copy-paste answers for the Chrome Web Store dashboard.
