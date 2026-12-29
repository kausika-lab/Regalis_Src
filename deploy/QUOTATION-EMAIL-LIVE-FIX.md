# Fix: "No mail server is configured (Microsoft Graph or SMTP)" when sending a quotation on live

**Who this is for:** the person with Remote Desktop access to the live server.
**Time:** about 10 minutes. **No code change and no database change.**

## What the message means

When a quotation is sent, the API looks for email settings in two places:

1. Microsoft 365 (Graph): all four values `MicrosoftGraph__TenantId`, `MicrosoftGraph__ClientId`,
   `MicrosoftGraph__ClientSecret` and `MicrosoftGraph__SenderEmail` must be set, or
2. SMTP: `Smtp__Host` must be set.

If neither is found, the send is stopped and this message is shown. The quotation stays a draft and
nothing is emailed. The code reads the same `MicrosoftGraph` settings that login (OTP) emails use,
so **the live API process cannot see its Microsoft 365 settings.**

The usual cause is a redeploy. `dotnet publish` writes a fresh `web.config` into the API folder, and
that removes the `<environmentVariables>` block where these values are kept.

## Step 1: confirm

On the server, open the live API folder (the IIS site that answers on `127.0.0.1:82`) and open `web.config`.
Look inside `<aspNetCore ...>` for:

```xml
<environmentVariables>
  <environmentVariable name="MicrosoftGraph__TenantId" value="..." />
  <environmentVariable name="MicrosoftGraph__ClientId" value="..." />
  <environmentVariable name="MicrosoftGraph__ClientSecret" value="..." />
  <environmentVariable name="MicrosoftGraph__SenderEmail" value="..." />
  <environmentVariable name="Otp__Channel" value="Graph" />
</environmentVariables>
```

- **Missing or any value empty:** this is the cause. Go to Step 2.
- **All four present and filled:** go to Step 4.

The API log also says which values are missing, on the line
`Quotation email to ... not sent: no mail transport is configured (MicrosoftGraph missing ...)`.

## Step 2: put the settings back

Take the four values from a backup of the old `web.config` (for example the folder a previous
deploy-*.cmd copied it to), or from the Azure portal: App registrations → the Regalis mail app
(Tenant ID, Client ID, and a client secret; create a new one if the old secret is lost).
The sender is the Microsoft 365 mailbox the emails come from.

Add the block above inside `<aspNetCore ...>` with the real values, and save.

So the next deploy does not wipe them again, choose one of these:
- set the same five names as **system environment variables** (System Properties → Environment
  Variables → System variables), then restart IIS with `iisreset`, **or**
- have the deploy script copy the saved `web.config` back over the published one after every publish.

Never commit the client secret to git.

## Step 3: restart and test

1. IIS Manager → Application Pools → the live API pool → **Recycle**.
2. Open a draft quotation on the live site → **Send** → Email → **Retry**.
3. The popup should close with the quotation marked Sent, and the email should arrive.
   A login (OTP) email is a second check: it uses the same settings.

## Step 4: if the settings are present but it still fails

- A different message, *"The mail service (Microsoft Graph) refused the message: ..."*, means the
  settings were found but Microsoft rejected them: an expired client secret, a missing **Mail.Send**
  (Application) permission with admin consent, or a sender mailbox that does not exist.
- If the message is still *"No mail server is configured"*, the settings are not reaching the process.
  Check that the block is inside the `<aspNetCore>` element of the **API** site's web.config (not the
  website's), check for typos (two underscores: `MicrosoftGraph__TenantId`), then recycle the pool again.
