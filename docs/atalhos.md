# iPhone shortcut

The shortcut talks only to your server on the home network.

## Create a token

1. Sign in.
2. Open **My account**, then **Shortcuts**.
3. Create a token and copy it. The value is shown once.

The token is stored as a hash and can be revoked on the same screen.

## Build the shortcut

In the Shortcuts app:

1. Create a shortcut. Turn on **Show in Share Sheet** and accept files.
2. **Get contents of URL**
   - URL: `http://SERVER-IP/api/jobs`
   - Method: POST
   - Headers: `Authorization` = `Bearer TOKEN`, `X-Requested-With` = `EverydayTools`, `Content-Type` = `application/json`
   - JSON body: `{"files":[{"name":"file","size":1}]}`. The size must be the real byte count.
3. Read `id` from the response.
4. PUT the shared file to `http://SERVER-IP/api/jobs/ID/files/0` with the same authorization headers.
5. POST `http://SERVER-IP/api/jobs/ID/run` with JSON `{"operation":"clean_share"}` or another catalog operation.
6. Poll `GET /api/jobs/ID` until `state` is `COMPLETED`.
7. Download `GET /api/jobs/ID/download/0`.

The phone and the server must be on the same network, unless you already use your own VPN.
