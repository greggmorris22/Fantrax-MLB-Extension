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

## Database Updates and Cloud Syncing

To update the player database used by this extension:
1. Ensure your master database is located at: `C:\Users\gregg\Documents\Vibecoding\Baseball_Player_ID_Database\Baseball_Player_ID_Database.csv`
2. Run `py scripts\update_db.py` from the project root to rebuild `data/player_map.csv` from the master file. It also asks MLB's stats site (statsapi.mlb.com) which players still have rookie eligibility (no more than 130 MLB at-bats and 50 MLB innings), which decides who gets the Prospect Savant link. To refresh just that rookie column during the season, run `py scripts\update_db.py --rookies-only`.
3. Commit and push `data/player_map.csv` to the `main` branch on GitHub. It must stay at the repo root, since that is the address the extension downloads from.
   
Note: Other users will automatically receive the latest data within 6 hours (or after refreshing the extension) without needing to update the extension's files manually.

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
- `scripts/update_db.py`: The underlying sync logic.
- `popup.html` and `popup.js`: Extension popup for status (how many players are loaded), legend and version number.
- `PRIVACY.md`: Privacy policy linked from the Chrome Web Store listing.
- `docs/chrome_web_store_listing.md`: Copy-paste answers for the Chrome Web Store dashboard.
