# CampusDesk

CampusDesk gives each school its own branded workspace for student records, daily attendance, marksheets, notices and the academic calendar.

## Review the app

From the repository root:

```powershell
python -m pip install -r requirements.txt
python school/server.py --demo --port 5501
```

Open [the local demo](http://127.0.0.1:5501/). The sign-in page has demo shortcuts for Administrator, Teacher and Parent. Sample records are fictional. The editable local demo saves changes in an ignored SQLite database.

1. As **Administrator**, open **School Settings** to set the school name, logo, theme, contact details, academic year and class sections. Add a student, then create their parent account in **User Accounts**.
2. As **Teacher**, record attendance or enter marks for the assigned class. Publish a result to make it visible to the linked parent account.
3. As **Parent**, open **My Child** and **Marks**. Check the notice board, notifications and school calendar.

## Deploy on Vercel

1. Import this repository into Vercel. Keep **Root Directory** at the repository root and use the **Flask** preset with its default build and output settings.
2. Connect a Postgres database from the Vercel Marketplace, for example Neon. Set **DATABASE_URL** in Vercel to the pooled TLS connection string. The database role needs permission to create schemas when provisioning. Give previews and production separate databases if both will be used. The server also recognizes **POSTGRES_URL**.
3. Before opening the deployment, provision its workspaces from a trusted terminal with the connection string for that same database. Keep connection strings and passwords out of Git and screenshots.

**Review deployment with fictional records**

```powershell
python -c "from school.server import initialize; initialize(True)"
```

Set `SCHOOL_DEMO=1` in Vercel and open `/s/demo`. The hosted demo allows sign-in and browsing. Run the editable local demo or provision a dedicated review workspace to test changes.

**Provision a new school**

Set `DATABASE_URL`, `SCHOOL_ADMIN_EMAIL` and a unique `SCHOOL_ADMIN_PASSWORD` of at least 12 characters in the terminal running this command:

```powershell
python school/server.py --create-school green-valley --name "Green Valley School"
```

Share `https://YOUR-DEPLOYMENT/s/green-valley` with that school. It starts with an administrator and empty student records. Repeat with a new slug and administrator credentials for each school. Set `SCHOOL_DEFAULT_WORKSPACE` to the slug that should open on the root URL. Production schools use their own login; leave `SCHOOL_DEMO` unset for a real-data deployment. Initial credentials are used by provisioning only.

## Architecture and verification

Each workspace uses its own Postgres schema in Vercel or its own SQLite file locally. School selection happens before authentication and account permissions are checked on every request. Passwords are hashed and session cookies are HTTP-only, with Secure enabled on Vercel. Vercel data lives in Postgres across restarts and redeployments.

```powershell
python -m unittest discover -s school -p "test_*.py"
node --check school/school.js
```

The current release includes operator-managed onboarding. Billing, self-serve school signup, and email/SMS delivery are outside this release. Before onboarding real student data, configure a production database with backups and verify the school's access and data-handling policies.

Deployment references: [Flask on Vercel](https://vercel.com/docs/frameworks/backend/flask) and [Postgres on Vercel](https://vercel.com/docs/postgres).
