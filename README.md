# GEN - Gamified Educational Network

[![Made with Django.](https://www.djangoproject.com/m/img/badges/djangomade124x25.gif)](http://www.djangoproject.com/)

GEN is a virtual learning management system that relies on principles of active observational practice, sharing of videos, and peer-to-peer, expert facilitated feedback.

For more information, check our pages at [www.maxsimgen.com](https://www.maxsimgen.com) and [maxSIMhealth](https://maxsimhealth.com/lms).

# Deployment
[![Deploy to DO](https://www.deploytodo.com/do-btn-blue.svg)](https://cloud.digitalocean.com/apps/new?repo=https://github.com/maxsimhealth/gen/tree/master)

Please check the [wiki](https://github.com/maxsimhealth/GEN/wiki) for specific details.

## Embedded content from other hosts

Course content is cleaned before it's shown, and embedded frames, video and audio are kept only when they come from the app's own storage, YouTube or Vimeo. If an instance's courses embed content hosted elsewhere (for example, Unity WebGL simulations in a separate Spaces bucket), list those origins in the `HTML_EMBED_ORIGINS` run-time variable, comma-separated:

```
HTML_EMBED_ORIGINS=https://my-content-bucket.tor1.digitaloceanspaces.com
```

Frames from other origins show up empty. To see what an instance's content embeds that isn't allowed, run this in the app's console:

```bash
python manage.py check_html_content
```

The same origins are allowed as frame and media sources in the Content-Security-Policy.

## Email

GEN sends email (sign-up confirmations, password resets, notices) through [Brevo](https://www.brevo.com), with [django-anymail](https://anymail.dev). Set the `BREVO_API_KEY` run-time variable, as an encrypted secret, to a Brevo v3 API key:

- **Key permissions:** restricted access, with only transactional email allowed (Read/write); everything else None.
- **Authorized IPs:** App Platform's outgoing addresses change on redeploys, so deactivate Brevo's IP blocking for API keys (**Settings → Security → Authorized IPs**), or give the app dedicated egress IPs and authorize those.
- **Sender:** verify the `DEFAULT_FROM_EMAIL` address, or its domain, in Brevo.

SendGrid is no longer supported: `SENDGRID_API_KEY` is ignored. If `BREVO_API_KEY` isn't set, `python manage.py check --deploy` warns (`gen.W001`) and any page that sends an email shows a "We couldn't send the email" page. Sending errors are logged with the provider's reason.

## Health checks

App Platform checks each instance over HTTP, on its own address. GEN answers two paths before Django's host check and HTTPS redirect, so they work without adding the container's IP to `DJANGO_ALLOWED_HOSTS`:

- `/healthz`: `ok` when the app and its database answer, otherwise `503`. Use it as the service's `health_check`: an instance that fails it gets no traffic.
- `/livez`: `ok` whenever a worker answers. Use it as the `liveness_health_check`: an instance that fails it is restarted. It doesn't check the database, so a database outage doesn't cause restart loops.

The deploy template (`.do/deploy.template.yaml`) sets both. For an existing app, add the two `health_check` and `liveness_health_check` blocks from it to the app spec.

# Local development
You only need Docker (Docker Desktop or OrbStack). The local stack runs entirely on your machine, with no cloud credentials:

| Service | What | URL |
|---|---|---|
| `gen` | Django app (gunicorn, auto-reload) | http://localhost:8000 |
| `postgres` | PostgreSQL 15 (same major version as production) | `localhost:5432` |
| `s3` | [SeaweedFS](https://github.com/seaweedfs/seaweedfs), S3-compatible storage for static and media files | http://s3.localhost:9000 |

```sh
cp config/example.env config/dev.env        # works as-is for local development
docker compose up --build
docker compose exec gen python manage.py createsuperuser
```

On every start, the `gen` service sets up the local bucket, runs `migrate` and uploads static files (`scripts/dev-start.sh`). The first start takes a little longer.

**Notes**
- **`s3.localhost`**: the app and your browser must reach the storage under the same name, because signed file URLs include it. Chrome and Firefox resolve `*.localhost` to your machine automatically. For Safari or command-line tools, add `127.0.0.1 s3.localhost` to `/etc/hosts`.
- **Debugging** (VS Code task `docker-compose: debug`): `docker compose -f docker-compose.yml -f docker-compose.debug.yml up --build`, then attach to `localhost:5678` ("Python: Remote Attach"). Django's runserver starts after the debugger attaches.
- **Using a real bucket instead**: put its settings in `config/dev-remote.env` and run `GEN_ENV_FILE=./config/dev-remote.env docker compose up`. The local bucket setup step skips any non-local endpoint.
- **Emails are not sent locally.** With `DJANGO_DEBUG=True`, every email the app sends (sign-up confirmation, password reset, ...) is printed to the app log, even if a provider key is set. This keeps a local copy of a production database from emailing real people. To send for real while debugging, set a key and `EMAIL_DELIVERY_IN_DEBUG=True`. To confirm a new account, copy the link from the log:
  ```sh
  docker compose logs gen | grep -A40 "[S]ubject:"
  ```
  The superuser created with `createsuperuser` does not need email confirmation.
- **Reset everything** (database and files): `docker compose down -v`.
- **Tests**: `docker compose exec gen python manage.py test --noinput`. Tests use a separate test database, so your data is untouched. For coverage, install the test tools once per container (`docker compose exec gen pip install --require-hashes --no-deps -r requirements-test.txt`), then:
  ```sh
  docker compose exec gen python -m coverage run manage.py test --noinput
  docker compose exec gen python -m coverage report    # fails below fail_under in app/.coveragerc, as CI does
  ```
- All ports are bound to `127.0.0.1`. `config/*.env` files are git-ignored except `config/example.env`.
- Dependencies: edit `app/requirements.in` (test-only tools: `app/requirements-test.in`), then regenerate the hash-pinned `.txt` file with the command in its header.

# Publications

## Book chapter
- A. Torres and maxSIMhealth Group (2021). [An interconnected collective of manufacturing, design, and simulation labs to advance medical simulation training](https://doi.org/10.1007/978-3-030-59608-8_8). In A. L. Brooks, S. Branham, B. Kapralos, A. Nakajima, J. Tyerman, and l. Jain (Eds.). Recent Advances in Technologies for Inclusive Well-Being: Virtual Patients, Gamification and Simulation. Springer-Verlag, Intelligent Systems Reference Library, vol. 196, Germany, pp. 141-176. DOI: 10.1007/978-3-030-59608-8_8

## Refereed Journal Articles
- M. Sivanathan, J. Micallef, K. M. Clarke, B. Gino, S. Joshi, S. Abdo, D. Buttu, M. Mnaymneh, S. Siraj, A. Torres, G. Brock, D. Button, C. Pereira, A. Dubrowski. ["The Development and Initial End-Point User Feedback of a 3D-Printed Adult Proximal Tibia IO Simulator"](https://doi.org/10.7759/cureus.25481). Technical Report. Cureus, May 2022, vol. 14(5), e25481, doi: 10.7759/cureus.25481
- M. Habti, F. Bénard, A. Arutiunian, S. Bérubé, D. Cadoret, L. Meloche-Dumas, A. Torres, B. Kapralos, F. Mercier, A. Dubrowski, E. Patocskai, ["Development and Learner-Based Assessment of a Novel, Customized, 3D Printed Small Bowel Simulator for Hand-Sewn Anastomosis Training"](https://www.cureus.com/articles/77885-development-and-learner-based-assessment-of-a-novel-customized-3d-printed-small-bowel-simulator-for-hand-sewn-anastomosis-training). Technical Report. Cureus, Dec. 2021, doi: 10.7759/cureus.20536
- A. Dubrowski, B. Kapralos, E. Peisachovich, C. Da Silva, and A. Torres, ["A Model for an Online Learning Management System for Simulation-Based Acquisition of Psychomotor Skills in Health Professions Education"](https://doi.org/10.7759/cureus.14055). Editorial. Cureus, Mar. 2021, doi: 10.7759/cureus.14055

## Refereed Conference Proceedings
- A. Torres, B. Kapralos, A. Uribe-Quevedo, E. Z. Quero, and A. Dubrowski, ["A gamified educational network for collaborative learning"](https://doi.org/10.1007/978-3-030-49932-7_26). In: Auer M.E., Tsiatsos T. (eds) _Internet of Things, Infrastructures and Mobile Applications. IMCL 2019. Advances in Intelligent Systems and Computing_, vol 1192. Springer, Cham., doi: 10.1007/978-3-030-49932-7_26
- P. Mutombo, A. Torres, B. Kapralos, B. Gamble, C. Adams, L. Lawson, A. Dubrowski and C. da Silva, ["An Innovative Virtual Learning Environment to Enhance Age-Friendly Cultural Competencies,"](https://ieeexplore.ieee.org/document/9529828) _COMPSAC 2021: Intelligent and Resilient Computing for a Collaborative World_, Jul. 12-16, 2021, doi: 10.1109/COMPSAC51774.2021.00195
- M. ElRaheb, F. Lebel-Guay, M. Younan, A. Dubrowski, F. Mercier, E. Patocskai, R. Younan, ["Broadcasting clinical activities of the mandatory surgical rotation to clerks in the light of COVID-19 on the Gamified  Educational  Network  (GEN)  platform, a pilot study."](https://doi.org/10.1503/cjs.021920), Canadian Conference for the Advancement of Surgical Education (C-CASE), Oct. 29-30, 2020, doi: 10.1503/cjs.021920.
- N. Guérard-Poirier, M. Beniey, L. Méloche-Dumas, A. Torres, M. Dhane, B. Misheva, A. Dubrowski, F. Mercier, E. Patocskai, [“A Gamified Network for Surgical Education during COVID-19: A Randomized Controlled Trial,”](https://doi.org/10.1503/cjs.021920) Canadian Conference for the Advancement of Surgical Education (C-CASE), Oct. 29-30, 2020, doi: 10.1503/cjs.021920.
- A. Torres, B. Kapralos, A. Uribe-Quevedo, E. Zea, A. Dubrowski, "A gamified educational network for collaborative learning". In: _Proceedings of the 2019 SIM-one SIM Expo_, Montreal, Canada, Oct. 21-22, 2019.
 
## Refereed Abstracts and Posters
- N. Guérard-Poirier, M. Beniey, L. Meloche-Dumas, A. Torres, B. Kapralos, M. Dhane, F. Mercier, A. Dubrowski, E. Patocskai, "Exploration of Remote Peer-to-Peer Learning in Preparation for Acquisition of Fundamental Surgical Skills: a Pilot Randomized Controlled Trial." _The 22nd International Meeting on Simulation in Healthcare (IMSH 2022)_, Los Angeles, California, USA. Jan. 15-19, 2022.
- P. Mutombo, A. Torres, B. Kapralos, B. Gamble, B. Momand, C. Adams, L. Lawson, C. da Silva, A. Dubrowski, "Using Community-Based Participatory Research to build an Innovative Virtual Environment to Enhance Age-friendly Cultural Competencies," _IFAs 15th Global Conference on Ageing "Rights Matter"_, Niagara Falls, Ontario, Canada, Nov. 10-12, 2021.
- N. Guérard-Poirier, M. Beniey, L. Meloche-Dumas, A. Torres, M. Dhane, B. Kapralos, F. Mercier, A. Dubrowski, E. Patocskai, "Virtual Simulation in Medical Education for the Acquisition of Fundamental Surgical Skills: a Randomized Controlled Trial," _The Royal College Simulation Summit_, Virtual, Nov. 4-5, 2021.
- P. Mutombo, A. Torres, B. Kapralos, B. Gamble, B. Momand, C. Adams, L. Lawson, C. da Silva, A. Dubrowski, ["Seniors Cultural Competency Virtual Learning Environment (SCCVLE): An Innovative Education Tool to enhance Competencies,"](https://mei2021.org/sites/default/files/2021-07/Abstracts%20and%20Programme%20MEI2021_16.07.2021_15.00.pdf) _MEI 2021 4th International Conference on Medical Education Informatics_, Virtual, The University of Nottingham, UK and the University of Malaya, Malaysia, Jul. 12-15, 2021.
D. Buttu, A. Torres, B. Kapralos, A. Dubrowski, B. Gino, A. Benson, ["Preliminary data results regarding the development of a virtual education simulation of an adult proximal tibia model for intraosseous insertion simulators to train pre-hospital healthcare providers,"](https://mei2021.org/sites/default/files/2021-07/Abstracts%20and%20Programme%20MEI2021_16.07.2021_15.00.pdf) _MEI 2021 4th International Conference on Medical Education Informatics_, Virtual, The University of Nottingham, UK and the University of Malaya, Malaysia, Jul. 12-15, 2021.
- A. Dubrowski, B. Kapralos, E. Patocskai, A. Torres, A. Arutiunian, S. Wahab, T. Weber, M. Mnaymneh, ["Online Health Experiential Learning Platform (HELP) - Utilizing Gamified Educational Networking and Three-Dimensional Printing for Distance Training,"](https://cgscholar.com/cg_event/events/L21/proposal/52917) _The Learner: Twenty-eighth International Conference on Learning_, Krakow, Poland, Jul. 9-11, 2021.
- N. Guérard-Poirier, M. Beniey, L. Meloche-Dumas, A. Torres, M. Dhane, F. Mercier, A. Dubrowski, E. Patocskai, "La Pédagogie Chirurgicale en temps de COVID-19: l’enseignement des points de suture avancés entre pairs à travers une plateforme en ligne," _L’Association Québécoise de Chirurgie (AQC) – 51e Congrès annuel 2021_, Virtual, Montréal, QC, May 21, 2021.
- N. Guérard-Poirier, M. Beniey, L. Meloche-Dumas, A. Torres, M. Dhane, F. Mercier, A. Dubrowski, E. Patocskai, "La Pédagogie Chirurgicale en temps de COVID-19: l’enseignement des points de suture avancés entre pairs à travers une plateforme en ligne," _Journée annuelle de la recherche du Centre de pédagogie appliquée aux sciences de la santé (CPASS)_, Université de Montréal, Virtual, Montréal, QC, May 19, 2021.
- S. Wahab, D. Smeeton, A. Torres, B. Kapralos, A. Dubrowski, "Application of hierarchical task analysis to construct experiential task analysis hands-on and on-line training modules to teach microtomy: A pilot study," _2020 Canadian Health Workforce Virtual Conference_, Dec. 9-10, 2020.

# Contributors
The previous iteration of GEN was called [OPEN](https://www.github.com/mangobug/OPEN) and was developed by [Zain Kahn](https://github.com/mangobug). GEN is currently being developed by [Andrei B. B. Torres](https://www.github.com/andreibosco/).

# Assets
- [Icomoon (free version)](https://icomoon.io/#icons-icomoon). License: [GPL](http://www.gnu.org/licenses/gpl.html) / [CC BY 4.0](http://creativecommons.org/licenses/by/4.0/)
- [Fontawesome (free version)](https://fontawesome.com/). License: [CC BY 4.0, SIL OFL 1.1, MIT](https://fontawesome.com/license/free)
