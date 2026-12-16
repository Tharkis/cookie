# Installing Recipe Box on Unraid

This takes about 10 minutes. You build the app's Docker image on the Unraid box
itself, then add the container from the included template. No GitHub account is needed.

## 1. Copy the zip onto the server

From your PC, copy `recipe-box.zip` into the **appdata** share
(`\\TOWER\appdata` on Windows, `smb://tower/appdata` on a Mac; use your server's
name or IP in place of TOWER).

If appdata isn't shared on your network, copy it to any share you can reach,
then use that share's path in step 2 instead of `/mnt/user/appdata`.

## 2. Unzip and build the image

In the Unraid web UI, click the **Terminal** icon (`>_`, top right) and paste:

```sh
mkdir -p /mnt/user/appdata/recipe-box-src
cd /mnt/user/appdata/recipe-box-src
unzip -o /mnt/user/appdata/recipe-box.zip
cd recipe-box
docker build -t recipe-box:latest .
```

The build takes a minute or two and ends with a line like `naming to docker.io/library/recipe-box:latest`.

The code goes in `recipe-box-src` on purpose. `/mnt/user/appdata/recipe-box` is where
the recipes themselves will be stored.

## 3. Install the template

Still in the terminal:

```sh
cp unraid/recipe-box.xml /boot/config/plugins/dockerMan/templates-user/my-recipe-box.xml
sed -i 's#ghcr.io/YOUR_GITHUB_USER/recipe-box:latest#recipe-box:latest#' /boot/config/plugins/dockerMan/templates-user/my-recipe-box.xml
```

## 4. Add the container

1. Go to the **Docker** tab and click **Add Container** at the bottom.
2. In the **Template** dropdown, choose **recipe-box** (under User templates).
3. Check two settings:
   - **Web UI port:** `8080`. If another container already uses 8080, change it to a free port, such as `8095`.
   - **Data:** `/mnt/user/appdata/recipe-box`. This is where recipes and photos are saved.
4. Click **Apply**.

Unraid may show a "pull access denied" or "image not found" message while it applies.
That's expected: it tries to download the image from the internet first, then uses the one
you just built. The container should still show as **started** in the Docker tab.
Unraid will also show the update status as "not available"; that's normal for a locally built image.

## 5. Open it

Go to `http://<your-unraid-ip>:8080` (or the port you picked), or click the container's
icon in the Docker tab and choose **WebUI**.

On her phone or tablet, open the same address and use **Add to Home Screen**
(Safari share menu, or the Chrome ⋮ menu). It then opens like an app.

The app only works on your home network. To reach it from outside the house, use a VPN
like Tailscale or WireGuard. Don't forward the port on your router, because the app has no login.

## Updating later

When you get a new `recipe-box.zip`, copy it over the old one and run:

```sh
cd /mnt/user/appdata/recipe-box-src
unzip -o /mnt/user/appdata/recipe-box.zip
cd recipe-box
docker build -t recipe-box:latest .
```

Then, in the Docker tab, click the recipe-box icon, choose **Edit**, and click **Apply**
without changing anything. That recreates the container on the new image. Her recipes
stay in `/mnt/user/appdata/recipe-box` and aren't touched.

## Backups

Everything lives in `/mnt/user/appdata/recipe-box`. If you use the Appdata Backup plugin,
it's included automatically.

## If something goes wrong

- **Container stops right away:** open its **Logs** from the Docker tab icon menu. The last few lines say why.
- **Page won't load:** check that the port in the address matches the one in the container settings.
- **`unzip: command not found`:** unzip the file on your PC instead and copy the `recipe-box` folder into
  `/mnt/user/appdata/recipe-box-src/`, then start from `cd recipe-box` in step 2.
