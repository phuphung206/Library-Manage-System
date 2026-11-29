-- Migration 001: e-mail outbox flag for notifications (Part 5).
-- Safe to run on an existing database; it does not delete any data.
USE library_management_system;
GO

IF COL_LENGTH('dbo.notifications', 'email_sent') IS NULL
BEGIN
    ALTER TABLE dbo.notifications ADD email_sent BIT NOT NULL CONSTRAINT df_notifications_email_sent DEFAULT 0;
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_notification_outbox')
    CREATE INDEX idx_notification_outbox ON dbo.notifications(email_sent, sent_at);
GO

-- Existing notifications were created before e-mail existed: do not send them retroactively.
UPDATE dbo.notifications SET email_sent = 1 WHERE email_sent = 0 AND sent_at < SYSDATETIME();
GO

IF NOT EXISTS (SELECT 1 FROM dbo.system_configs WHERE config_key = 'DAMAGE_FINE_PERCENT')
    INSERT INTO dbo.system_configs (config_key, config_value, description)
    VALUES ('DAMAGE_FINE_PERCENT', N'50', N'Damaged book compensation (% of cover price). Lost books cost 100% of cover price');
GO

PRINT 'Migration 001 applied.';
GO
