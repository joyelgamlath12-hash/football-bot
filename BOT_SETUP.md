# Football bot — setup (එක පාරයි)

1. github.com එකේ **Public** repository එකක් හදන්න.
2. මේ zip එක extract කරලා ඔක්කොම files upload කරන්න (Add file → Upload files).
   `.github` folder එක upload වුණේ නැත්නම්: Add file → Create new file → නම `.github/workflows/bot.yml` → content එක paste කරන්න.
3. Settings → Pages → Deploy from a branch → `main`, `/docs` → Save.
4. football-data.org එකේ free register වෙලා token එක ගන්න.
5. buffer.com එකේ free account එකක් හදලා YouTube, TikTok, Facebook Page connect කරන්න. Settings වලින් API key එකක් හදන්න.
6. Repository → Settings → Secrets and variables → Actions → New repository secret:
   - `FOOTBALL_TOKEN`
   - `BUFFER_KEY`
7. Actions tab → football-bot → Run workflow (test).

**අවධානයට:** අලුතින් ඉවර වුණු match එකක් තිබ්බොත් test run එක ඇත්තටම public post කරයි.

- League වෙනස් කරන්න: `bot.yml` එකේ `COMPETITION` (PL, PD, SA, BL1, FL1, CL).
- එක run එකකට match එකයි. Video එකේ sound නැහැ.
- Error ආවොත් Actions log එක copy කරලා එවන්න.
