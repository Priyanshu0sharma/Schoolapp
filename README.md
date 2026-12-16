# CampusDesk

CampusDesk gives each school its own branded workspace for student records, daily attendance, marksheets, notices and the academic calendar.

The attendance register opens on the current school date (India time). Staff can select earlier dates and correct individual entries. One record is saved per student per date, with unmarked students reported separately. Calendar holidays close the register for the affected days. Parents can view a specific day and the selected month's history.

## Neon Postgres and Realtime

```powershell
neon init -y --org-id org-frosty-dew-26663248 --project-id dark-sky-33703116 --branch production --services postgres,realtime
$env:CAMPUSDESK_REALTIME_ORIGINS = 'http://127.0.0.1:5505,https://YOUR-PROJECT.vercel.app'
neon deploy
python -m pip install -r requirements.txt
npm ci
npm run build
npm start
```

Replace the example Vercel origin with the actual deployment origin before applying the allowlist. For an existing allowlist, include every origin that should remain permitted. Neon writes service values to `.env.local` or `.env`. Flask and school provisioning commands read these files; environment values take precedence. In Vercel, set `DATABASE_URL`, `NEON_REALTIME_URL` and `NEON_REALTIME_SECRET` in the project environment. Keep the secret server-side.

The school portal subscribes to notification revisions after login. Attendance exceptions, published marks and notices can refresh the relevant parent or school view immediately. The authenticated portal API still serves the records, and the 30-second refresh remains available when a subscription is unavailable. The product tour is independent of both services.

Run `python smoke_neon.py --require-realtime` to create a temporary school schema, test student and attendance writes through HTTP, and confirm delivery of a notice over Realtime. The smoke test drops its schema afterward. Use a Neon development branch for repeat testing. To verify the UI, sign in as the parent in one browser and as the teacher in another. Mark the linked student absent or late and save. The parent page should reflect the change before the 30-second refresh.

## Platform Admin (Phase 1)

The Flask app serves the platform console at `/admin` and the individual school portals at `/s/<school-slug>`. Platform owners and supervisors have a separate session from school users.

```powershell
python -m pip install -r requirements.txt
python -m school.platform_control init-owner --email owner@example.com --name "Platform Owner"
python -m flask --app app run --port 5503
```

Sign in at [the local Admin App](http://127.0.0.1:5503/admin) with the password entered during setup. In **Schools**, create a workspace and its initial school administrator. Share the school's portal link separately with that administrator. For an existing workspace, register it in the platform catalog with:

```powershell
python -m school.platform_control register-existing green-valley
```

In **Supervisors**, create an operator account and assign schools. Supervisors can view aggregate attendance, enrollment, results and account counts for their assignments. Only the owner can change subscriptions, assignments or modules. Suspension blocks school logins and protected portal requests. The subscription dashboard measures configured monthly plan value, with payment collection outside the current phase.

Owner setup and existing-school registration must use the same database as the deployed app. For Vercel, set `DATABASE_URL` in the terminal before running the setup command and in the deployment environment. The owner password is prompted in the terminal or supplied through `PLATFORM_OWNER_PASSWORD` for the setup command. Keep it out of the repository and deployment variables. SQLite files, real school records and initial passwords should never be committed.

The next phases build out school staff roles and operations, then a separate Parents App. The existing school portal continues to provide the original school/admin, teacher and parent workflows.

## Review the app

Open `/review/` on the deployment for the public, mobile-friendly product tour. It needs no login, seed command, or database. In **School Management**, change Aarav's attendance or post a notice, then open **Parents** to see the update. In **Platform Admin**, change Cedar Grove's subscription or modules and check the effect in the other views. Demo changes live only in the current tab and **Reset demo** restores the sample data.

For the public review link only, `python build_review.py` prepares a static Vercel project in `.review-deploy/`. Deploy that directory with the **Other** preset and no build command. It includes only the fictional tour and its visual assets. To share a protected Vercel preview, use its deployment's **Share** menu to create a [shareable link](https://vercel.com/docs/deployment-protection/methods-to-bypass-deployment-protection/sharable-links).

The complete Flask deployment serves `/review/` from the same repository. On Vercel, the root URL opens the tour by default when no database is configured. Set `SCHOOL_REVIEW_HOME=1` to keep the tour as the home page after connecting Postgres. Keep `/admin` and `/s/<slug>` for authenticated operator and school workflows.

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

1. Import this repository into Vercel. Keep **Root Directory** at the repository root and select the **Flask** preset. Leave the dashboard's build and output overrides unset so `vercel.json` builds the Realtime asset.
2. Connect a Postgres database from the Vercel Marketplace, for example Neon. Set **DATABASE_URL** in Vercel to the pooled TLS connection string. The database role needs permission to create schemas when provisioning. Give previews and production separate databases if both will be used. The server also recognizes **POSTGRES_URL**.
3. Before opening the deployment, provision its workspaces from a trusted terminal with the connection string for that same database. Keep connection strings and passwords out of Git and screenshots.

The generated Realtime browser asset is committed so Git-based Flask deployments can serve it even when they snapshot static files before the custom build. If you change the browser integration or SDK dependency, run `npm run build` and commit the updated asset.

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
