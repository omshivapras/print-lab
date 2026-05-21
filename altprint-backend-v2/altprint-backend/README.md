# Alt Print – Production Backend

> Smart Xerox/Printing Service · Android & iOS · FastAPI + MongoDB + Redis

---

## Tech Stack

| Layer | Technology |
|---|---|
| Framework | Python 3.12 + FastAPI |
| Database | MongoDB 7 (Motor async driver) |
| Cache / Pub-Sub | Redis 7 |
| Task Queue | Celery + Celery Beat |
| File Storage | AWS S3 or Cloudflare R2 |
| Encryption | AES-256-CBC (pycryptodome) |
| Authentication | JWT (access + refresh tokens) + bcrypt |
| Payments | Razorpay (UPI / QR / Card) |
| Real-time | WebSockets + Redis Pub/Sub |
| Containerisation | Docker + Docker Compose + Nginx |

---

## Quick Start (Local Dev)

```bash
# 1. Clone and enter project
cd altprint-backend

# 2. Set up environment
cp .env.example .env
# Edit .env with your credentials

# 3. Start all services
docker-compose --profile dev up

# 4. API is live at:
#    http://localhost:8000
#    http://localhost:8000/docs  (Swagger UI)
#    http://localhost:8081       (Mongo Express)
```

---

## Project Structure

```
altprint-backend/
├── app/
│   ├── api/v1/endpoints/
│   │   ├── auth.py           # Register, login, refresh, logout
│   │   ├── files.py          # Multi-file upload with AES-256 + page detection
│   │   ├── orders.py         # Create, track, cancel orders
│   │   ├── payments.py       # Razorpay integration
│   │   ├── system.py         # Public system config (no auth)
│   │   ├── super_admin.py    # Super admin control panel
│   │   ├── shop_admin.py     # Shop admin control panel
│   │   └── websocket.py      # Real-time WebSocket updates
│   ├── config/
│   │   └── settings.py       # All env-var config (Pydantic Settings)
│   ├── core/
│   │   ├── database.py       # MongoDB Motor connection + indexes
│   │   └── redis_client.py   # Redis async client + pub/sub
│   ├── middleware/
│   │   ├── auth.py           # JWT verification + RBAC dependencies
│   │   └── control_system.py # Platform gate (maintenance/shutdown/flags)
│   ├── models/
│   │   └── models.py         # All MongoDB document models
│   ├── schemas/
│   │   └── schemas.py        # All Pydantic request/response schemas
│   ├── services/
│   │   ├── feature_flag_service.py  # Control system core
│   │   ├── storage_service.py       # S3/R2 upload + AES encryption
│   │   ├── pricing_service.py       # Dynamic pricing engine
│   │   ├── payment_service.py       # Razorpay service
│   │   └── audit_service.py         # Immutable audit logging
│   ├── utils/
│   │   ├── encryption.py     # AES-256-CBC utilities
│   │   ├── geo.py            # Haversine distance + delivery radius
│   │   └── file_processor.py # Page count detection (PDF/DOCX/image)
│   ├── workers/
│   │   ├── celery_app.py     # Celery config + beat schedule
│   │   └── tasks.py          # Auto-delete, orphan cleanup, notifications
│   └── main.py               # FastAPI app + middleware + routers
├── nginx/
│   └── nginx.conf            # Production reverse proxy
├── scripts/
│   └── mongo-init.js         # MongoDB initialization
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── AltPrint.postman_collection.json
```

---

## API Overview

### Public Endpoints (no auth)
| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Liveness probe |
| `GET` | `/api/v1/system/config` | System on/off state |
| `GET` | `/api/v1/system/active-features?shop_id=X` | Frontend feature map |
| `WS`  | `/api/v1/ws/updates?user_id=X&shop_id=Y` | Real-time push |

### Auth
| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/auth/register` | Create account |
| `POST` | `/api/v1/auth/login`    | Login (email or phone) |
| `POST` | `/api/v1/auth/refresh`  | Refresh access token |
| `POST` | `/api/v1/auth/logout`   | Invalidate refresh token |
| `GET`  | `/api/v1/auth/me`       | Get profile |

### Files
| Method | Path | Description |
|---|---|---|
| `POST`  | `/api/v1/files/upload`          | Multi-file upload (AES-256 encrypted) |
| `GET`   | `/api/v1/files/my-files`        | List uploaded files |
| `GET`   | `/api/v1/files/{id}`            | File metadata |
| `PUT`   | `/api/v1/files/{id}/customize`  | Update print customization |
| `DELETE`| `/api/v1/files/{id}`            | Manual delete |

### Orders
| Method | Path | Description |
|---|---|---|
| `POST`  | `/api/v1/orders/price-estimate` | Price quote |
| `POST`  | `/api/v1/orders/`               | Create order |
| `GET`   | `/api/v1/orders/{id}`           | Live order tracking |
| `GET`   | `/api/v1/orders/my-orders`      | Order history |
| `POST`  | `/api/v1/orders/{id}/cancel`    | Cancel order |

### Payments
| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/payments/create`  | Create Razorpay order |
| `POST` | `/api/v1/payments/verify`  | Verify payment signature |
| `POST` | `/api/v1/payments/webhook` | Razorpay webhook handler |

### Super Admin
| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/admin/super/app/shutdown`   | Shut down / re-enable app |
| `POST` | `/api/v1/admin/super/maintenance`    | Toggle maintenance mode |
| `POST` | `/api/v1/admin/super/emergency-lock` | Instant platform freeze |
| `POST` | `/api/v1/admin/super/toggle`         | Toggle global switches |
| `POST` | `/api/v1/admin/super/disable-api`    | Disable a specific API path |
| `GET/POST/PUT/DELETE` | `/api/v1/admin/super/flags` | Feature flag management |
| `GET`  | `/api/v1/admin/super/analytics`      | Platform analytics |
| `GET`  | `/api/v1/admin/super/audit-logs`     | Immutable audit log |

### Shop Admin
| Method | Path | Description |
|---|---|---|
| `GET/PATCH` | `/api/v1/admin/shop/{id}/config`            | Shop config |
| `GET/POST/PUT/DELETE` | `/api/v1/admin/shop/{id}/flags`   | Shop-scoped flags |
| `POST`      | `/api/v1/admin/shop/{id}/quick/disable-bw`  | Disable B&W printing |
| `POST`      | `/api/v1/admin/shop/{id}/quick/disable-color` | Disable color |
| `POST`      | `/api/v1/admin/shop/{id}/quick/disable-delivery` | Disable delivery |
| `GET`       | `/api/v1/admin/shop/{id}/orders`            | Shop order list |
| `GET/PUT`   | `/api/v1/admin/shop/{id}/pricing`           | Pricing config |

---

## React Native / Mobile Integration

### 1. On App Start
```javascript
const res = await fetch(`${API_URL}/api/v1/system/active-features?shop_id=${SHOP_ID}`);
const { app_enabled, maintenance_mode, features } = await res.json();

if (!app_enabled || maintenance_mode) {
  showMaintenanceScreen();
  return;
}

// Show/hide buttons based on features
if (!features.color_print)    hideColorPrintOption();
if (!features.spiral_binding) hideSpiralBindingOption();
if (!features.delivery)       hideDeliveryOption();
```

### 2. Real-Time Updates (WebSocket)
```javascript
const ws = new WebSocket(`wss://${API_HOST}/api/v1/ws/updates?user_id=${userId}&shop_id=${shopId}`);

ws.onmessage = (e) => {
  const event = JSON.parse(e.data);

  switch (event.event) {
    case 'order_status_update':
      updateOrderCard(event.order_id, event.status);
      break;
    case 'payment_success':
      showPaymentSuccessModal(event.order_id);
      break;
    case 'flag_update':
      // Feature disabled – hide button immediately
      if (!event.enabled) hideFeatureButton(event.feature_name);
      break;
    case 'system_config_update':
      if (event.payload.maintenance_mode) showMaintenanceScreen();
      break;
  }
};

// Keepalive ping every 25 seconds
setInterval(() => ws.send('ping'), 25000);
```

### 3. Razorpay Payment Flow
```javascript
// Step 1: Create Razorpay order
const { razorpay_order_id, razorpay_key_id, amount } = await api.post('/payments/create', { order_id });

// Step 2: Open Razorpay SDK
RazorpayCheckout.open({
  key: razorpay_key_id,
  order_id: razorpay_order_id,
  amount,
  currency: 'INR',
  name: 'Alt Print',
  description: 'Print Order Payment',
  handler: async (data) => {
    // Step 3: Verify on backend
    await api.post('/payments/verify', {
      razorpay_order_id: data.razorpay_order_id,
      razorpay_payment_id: data.razorpay_payment_id,
      razorpay_signature: data.razorpay_signature,
      order_id,
    });
    // Payment confirmed – WebSocket will push the status update
  }
});
```

---

## Security Features

| Feature | Implementation |
|---|---|
| Password hashing | bcrypt (passlib) |
| Token auth | JWT RS256 – access (1hr) + refresh (30d) |
| File encryption | AES-256-CBC with random IV per file |
| Filename obfuscation | SHA-256 hashed filenames in S3 |
| No public URLs | All S3 access via presigned URLs |
| Rate limiting | 200 req/min global, 10 req/min on auth |
| CORS | Configurable per environment |
| Geo restriction | Haversine delivery radius enforcement |
| RBAC | 3 roles: user / shop_admin / super_admin |
| Audit logging | Immutable log with 90-day TTL |
| Emergency lock | Instantly freezes entire platform |
| API disabling | Per-path toggle without server restart |

---

## Control System Precedence

```
Super Admin disables feature globally
    ↓
Shop Admin CANNOT re-enable it
    ↓
Shop Admin can only FURTHER restrict
    ↓
Frontend hides the button within 5 seconds
(Redis cache TTL) or instantly via WebSocket
```

---

## MongoDB Collections

| Collection | Purpose | TTL |
|---|---|---|
| `users` | User accounts | – |
| `files` | Uploaded file metadata | Auto-delete via `delete_after` field |
| `orders` | Print orders | – |
| `payments` | Razorpay payment records | – |
| `system_config` | Global on/off switches (singleton) | – |
| `feature_flags` | Dynamic feature flags | – |
| `shop_configs` | Per-shop configuration | – |
| `pricing_configs` | Per-shop pricing rules | – |
| `notifications` | User notifications | – |
| `audit_logs` | Immutable admin action log | 90 days |

---

## Environment Variables

See `.env.example` for a full annotated list.

Required: `SECRET_KEY`, `AES_KEY`, `MONGODB_URL`

---

## Production Deployment

```bash
# 1. Set up .env with production credentials
# 2. Build and start
docker-compose --profile prod up -d

# 3. View logs
docker-compose logs -f api

# 4. Scale API workers
docker-compose up -d --scale api=3
```

---

## Generate Secret Keys

```bash
# SECRET_KEY
openssl rand -hex 32

# AES_KEY (must be 32 bytes = 64 hex chars)
openssl rand -hex 32
```
