# Recipe Box

A small self-hosted recipe app for the family. Each recipe is shown like the paper
recipe card: name, ingredients and directions on the left, and difficulty, serves,
prep time, cook time, cooking temp, where the recipe came from, and notes on the side.

- Search by recipe name, ingredient, or both (try `corn syrup` or `yeast flour`).
- Browse by category (Bread, Soups, Dinner…). Add, rename or remove categories any time.
- Works on a PC, tablet or phone. On a phone you can "Add to Home Screen" so it opens like an app.
- **Cooking mode** keeps the screen awake and lets you tap off ingredients and steps as you go.
- **Autosave:** while adding or editing a recipe, changes are saved every couple of seconds
  (to the server, plus a copy on the device). Unfinished recipes show at the top of the home
  page so she can pick up where she left off. Photos are only kept once she presses Save.
- Favorites, a photo per recipe, and a print button that prints just the recipe card.
- **Meals on hand:** a list of ready meals with how many you have. Tap − / + to change the count.
  Open a meal to link it to recipes (tap one to read it, with a button back to the meal) and to
  list its ingredients with their own counts.
- **Shopping:** several shopping lists at once, each with a **Done shopping** button that archives
  it (unticked items can move to another list). Lists group by store or by type, with
  out-of-stock items first, and anything out of stock that isn't on the list is one tap away.
  Ticking an item off adds it to your stock.
- **Stock:** every item you buy (food, pet food, soap, batteries…) with a type, a count, the
  stores that sell it and the usual one. Out-of-stock items come first. The cart button next to
  any ingredient, in a meal, on a recipe or in Stock, adds it to the shopping list.
- **Stores & types:** add your stores with a short icon label and a color (or show full names),
  and set the order the groups appear in.
- Everything is stored in one folder (`/data`): a SQLite database and a `photos` folder.

On first start it adds three example recipes from the notebook (Bread Bowls,
Cinnamon Roll Insides, and the start of 3 Loaf Sandwich Bread). Edit or delete them freely.
Set `SEED_EXAMPLES=false` before the first start to begin empty.

## Run with Docker Compose (any machine)

```sh
docker compose up -d --build
```

Then open http://SERVER-IP:8080. Recipes live in `./data` next to the compose file.
Set `PUID`/`PGID` in `docker-compose.yml` to the user that should own that folder
(`id -u` / `id -g`).

Plain Docker works too:

```sh
docker build -t recipe-box .
docker run -d --name recipe-box -p 8080:8080 -v /path/to/recipe-data:/data --restart unless-stopped recipe-box
```

## Run on Unraid

**Option A: build on the Unraid box (no GitHub needed).** Copy this folder to a share,
e.g. `/mnt/user/appdata/recipe-box-src`, then in the Unraid terminal:

```sh
cd /mnt/user/appdata/recipe-box-src
docker build -t recipe-box:latest .
cp unraid/recipe-box.xml /boot/config/plugins/dockerMan/templates-user/my-recipe-box.xml
sed -i 's#ghcr.io/tharkis/recipe-box:latest#recipe-box:latest#' /boot/config/plugins/dockerMan/templates-user/my-recipe-box.xml
```

Go to **Docker → Add Container**, pick **recipe-box** from the Template dropdown, check the
port and data path (default `/mnt/user/appdata/recipe-box`), and click **Apply**.
After updating the code later, re-run the `docker build` line and restart the container.

**Option B: pull the published image.** The included workflow
(`.github/workflows/docker.yml`) publishes `ghcr.io/tharkis/recipe-box:latest` on every
push to `main` of [Tharkis/cookie](https://github.com/Tharkis/cookie). The repo is private,
so the package starts private too: either make the package public in GitHub
(Packages → recipe-box → Package settings → Change visibility), or log Unraid in with
`docker login ghcr.io -u Tharkis` and a personal access token that has `read:packages`.
Copy `unraid/recipe-box.xml` into `/boot/config/plugins/dockerMan/templates-user/`
as is, and add the container as above.
Unraid's "check for updates" will then pick up new versions.

## Settings

| Variable | Default | What it does |
| --- | --- | --- |
| `APP_TITLE` | `Recipe Box` | Name shown at the top of the app |
| `PUID` / `PGID` | `99` / `100` | Owner of the `/data` folder (Unraid's nobody:users) |
| `SEED_EXAMPLES` | `true` | Add the example recipes when the database is brand new |
| `PORT` | `8080` | Port inside the container |

## Backups

Back up the data folder (`/mnt/user/appdata/recipe-box` on Unraid). The CA Backup /
Appdata Backup plugin covers it automatically.

## Security note

There are no logins. It's meant for your home network; don't expose port 8080 to the
internet directly. If you want to reach it from outside, put it behind a VPN
(Tailscale/WireGuard) or a reverse proxy with authentication.

## Tips for entering recipes

- Ingredients: one per line. A line ending in a colon (`Topping:`) becomes a sub-heading.
- Directions: one step per line; steps are numbered automatically.
- Times and temps are free text, so `30-35 min` or `400°F` are fine.

## Developing

```sh
pip install -r app/requirements.txt
DATA_DIR=./data python app/app.py
```
