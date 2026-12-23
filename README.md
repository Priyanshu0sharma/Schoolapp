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

### School and Parent Workspaces

- **School administrator** manages accounts, linked children, branding and class sections. **Principal** and **Vice Principal** manage academic and office records without access to account administration. **Teachers** work in their assigned class. **Accountants** can see student identifiers and fees, but not attendance, results or student profiles.
- **Admissions** records applications for staff review. Enrolling an application creates the student record in the same transaction.
- **Attendance** is recorded by school date in IST. **Change log** shows the previous status, new status and staff member for new writes. Editing a student's class or roll takes effect today; the previous placement still determines earlier class registers. Records from before this upgrade start with the previously stored class (earlier transfers cannot be reconstructed).
- **Academics** groups marks by April–March academic year, so assessment names can repeat across years. **Report card** displays one student's published assessment and can be printed from the browser. The customizable school year label is separate from the April–March reporting rule.
- **Fees** records school charges and manually received payments, including partial payments and receipts. It does not process online payments. **Homework** and **Timetable** are visible to families of the relevant classes.
- **Parents** sign in at their school's portal with a parent account and can switch between linked children. Separate native apps, transport, library, online payments and bulk year rollover are not included in this release.

The first authenticated request for each school upgrades that school's existing schema in a transaction. The configured Postgres role must own the tenant tables or have equivalent schema privileges. Back up production data before rollout. Staff and parents do not run a migration or enter anything in the Neon SQL Editor.

## Review the app

Open `/review/` on the deployment for the public, mobile-friendly product tour. It needs no login, seed command, or database. In **School Management**, change Aarav's attendance or post a notice, then open **Parents** to see the update. In **Platform Admin**, change Cedar Grove's subscription or modules and check the effect in the other views. Demo changes live only in the current tab and **Reset demo** restores the sample data.

For the public review link only, `python build_review.py` prepares a static Vercel project in `.review-deploy/`. Deploy that directory with the **Other** preset and no build command. It includes only the fictional tour and its visual assets. To share a protected Vercel preview, use its deployment's **Share** menu to create a [shareable link](https://vercel.com/docs/deployment-protection/methods-to-bypass-deployment-protection/sharable-links).

The complete Flask deployment serves `/review/` from the same repository. The root URL opens the school portal, and `/review/` opens the public tour. The school portal requires Postgres on Vercel. Use `/admin` for platform operators and `/s/<slug>` for a specific school.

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

### Study Material and Android

Teachers can add notes, a PDF (up to 2 MB), and/or an HTTPS link in **Study Material** for their assigned class. School leadership can publish across classes. Subjects are typed by staff. Drafts are private. Share `/s/<school-slug>/study` for password-free access to published material. Schools can review reported resources and unpublish them.

The Android launcher opens `/app`, where users enter a school code or link. See [Android build and Play release instructions](android/README.md).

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
