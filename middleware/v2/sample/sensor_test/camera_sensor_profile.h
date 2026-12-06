#ifndef CAMERA_SENSOR_PROFILE_H
#define CAMERA_SENSOR_PROFILE_H

static int camera_sensor_config(const SAMPLE_INI_CFG_S *config, int external_clock, int skip_reset)
{
	int os04a10 = config->enSnsType[0] == OV_OS04A10_MIPI_4M_1440P_30FPS_12BIT;
	const CVI_S16 os04a10_lanes[5] = {2, 1, 3, 0, 4};

	if (config->devNum != 1 ||
		(!os04a10 && config->enSnsType[0] != GCORE_GC2093_MIPI_2M_30FPS_10BIT) ||
		config->enWDRMode[0] != WDR_MODE_NONE || config->stMclkAttr[0].bMclkEn ||
		config->u8HwSync[0] || config->s16SwitchGpio[0] >= 0 ||
		config->s32SnsI2cAddr[0] != (os04a10 ? 54 : 55) || config->MipiDev[0] != 0 ||
		(os04a10 && (config->s32BusId[0] != 4 ||
			memcmp(config->as16LaneId[0], os04a10_lanes, sizeof(os04a10_lanes)) != 0))) {
		fprintf(stderr, "Camera requires a supported linear sensor and its matching CSI/I2C configuration; "
			"no board MCLK, GPIO switching or hardware sync.\n");
		return -1;
	}
	if (external_clock != 1 || skip_reset != !os04a10) {
		fprintf(stderr, "%s requires external_sensor_clock=1 and skip_sensor_reset=%d.\n",
			os04a10 ? "Sipeed OS04A10" : "GC2093", !os04a10);
		return -1;
	}
	return 0;
}

#endif
