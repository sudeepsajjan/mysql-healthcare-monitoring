-- Real-Time Healthcare Data Monitoring Schema (MySQL 8.0)
CREATE DATABASE IF NOT EXISTS healthcare_monitoring;
USE healthcare_monitoring;

-- 1. Patient Metadata Table
DROP TABLE IF EXISTS clinical_alerts;
DROP TABLE IF EXISTS vital_readings_baseline;
DROP TABLE IF EXISTS vital_readings_optimized;
DROP TABLE IF EXISTS patients;

CREATE TABLE patients (
    patient_id INT PRIMARY KEY,
    external_case_id INT NOT NULL,
    ward VARCHAR(50) NOT NULL DEFAULT 'ICU-Surgical',
    admitted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2. Baseline Vital Readings Table (Unoptimized: single PK, no composite index, no partitioning)
CREATE TABLE vital_readings_baseline (
    reading_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    patient_id INT NOT NULL,
    recorded_at DATETIME NOT NULL,
    heart_rate DECIMAL(5,1) NULL,
    spo2 DECIMAL(5,1) NULL,
    bp_sys DECIMAL(5,1) NULL,
    bp_dia DECIMAL(5,1) NULL,
    temp_c DECIMAL(4,2) NULL,
    ingested_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)
) ENGINE=InnoDB;

-- 3. Optimized Vital Readings Table (Composite index + Time-based RANGE partitioning)
CREATE TABLE vital_readings_optimized (
    reading_id BIGINT AUTO_INCREMENT,
    patient_id INT NOT NULL,
    recorded_at DATETIME NOT NULL,
    heart_rate DECIMAL(5,1) NULL,
    spo2 DECIMAL(5,1) NULL,
    bp_sys DECIMAL(5,1) NULL,
    bp_dia DECIMAL(5,1) NULL,
    temp_c DECIMAL(4,2) NULL,
    ingested_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    PRIMARY KEY (reading_id, recorded_at),
    INDEX idx_patient_time (patient_id, recorded_at)
) ENGINE=InnoDB
PARTITION BY RANGE COLUMNS (recorded_at) (
    PARTITION p_h00 VALUES LESS THAN ('2026-12-31 01:00:00'),
    PARTITION p_h01 VALUES LESS THAN ('2026-12-31 02:00:00'),
    PARTITION p_h02 VALUES LESS THAN ('2026-12-31 03:00:00'),
    PARTITION p_future VALUES LESS THAN (MAXVALUE)
);

-- 4. Real-Time Clinical Alerts Table
CREATE TABLE clinical_alerts (
    alert_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    patient_id INT NOT NULL,
    recorded_at DATETIME NOT NULL,
    metric VARCHAR(32) NOT NULL,
    metric_value DECIMAL(6,2) NOT NULL,
    severity ENUM('WARNING', 'CRITICAL') NOT NULL,
    alert_message VARCHAR(255) NOT NULL,
    created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    INDEX idx_alert_patient_time (patient_id, created_at)
) ENGINE=InnoDB;

-- 5. Real-Time Alerting Trigger on Optimized Table
DELIMITER //
CREATE TRIGGER trg_vital_alert_optimized
AFTER INSERT ON vital_readings_optimized
FOR EACH ROW
BEGIN
    IF NEW.spo2 IS NOT NULL AND NEW.spo2 < 90.0 THEN
        INSERT INTO clinical_alerts (patient_id, recorded_at, metric, metric_value, severity, alert_message)
        VALUES (NEW.patient_id, NEW.recorded_at, 'SpO2', NEW.spo2, 'CRITICAL',
                CONCAT('Hypoxemia detected: SpO2 = ', NEW.spo2, '%'));
    END IF;

    IF NEW.heart_rate IS NOT NULL AND (NEW.heart_rate > 120.0 OR NEW.heart_rate < 45.0) THEN
        INSERT INTO clinical_alerts (patient_id, recorded_at, metric, metric_value, severity, alert_message)
        VALUES (NEW.patient_id, NEW.recorded_at, 'HeartRate', NEW.heart_rate, 'CRITICAL',
                CONCAT('Abnormal heart rate: ', NEW.heart_rate, ' bpm'));
    END IF;

    IF NEW.bp_sys IS NOT NULL AND (NEW.bp_sys > 160.0 OR NEW.bp_sys < 80.0) THEN
        INSERT INTO clinical_alerts (patient_id, recorded_at, metric, metric_value, severity, alert_message)
        VALUES (NEW.patient_id, NEW.recorded_at, 'BP_SYS', NEW.bp_sys, 'WARNING',
                CONCAT('Abnormal systolic BP: ', NEW.bp_sys, ' mmHg'));
    END IF;
END//
DELIMITER ;
