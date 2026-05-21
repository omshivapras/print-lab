// Alt Print – MongoDB Initialization Script
// Runs once when MongoDB Docker container is first created.
// Creates the altprint database and an application user.

db = db.getSiblingDB('altprint');

db.createUser({
  user: 'altprint_app',
  pwd: 'altprint_app_pass',   // override in production via env
  roles: [
    { role: 'readWrite', db: 'altprint' }
  ]
});

// Create system_config singleton
db.system_config.insertOne({
  config_key: 'global',
  app_enabled: true,
  maintenance_mode: false,
  emergency_lock: false,
  uploads_enabled: true,
  payments_enabled: true,
  delivery_enabled: true,
  printing_enabled: true,
  login_register_enabled: true,
  order_creation_enabled: true,
  disabled_apis: {},
  updated_at: new Date(),
});

print('✅ Alt Print MongoDB initialized successfully.');
