
#include <stdint.h>
#include <string.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <errno.h>
#include <unistd.h>
#include <sys/time.h>
#include <sys/param.h>
#include <inttypes.h>

#include <fcntl.h>		/* low-level i/o */
#include <signal.h>
#include <sys/file.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <stddef.h>
#include <time.h>
#include "cvi_buffer.h"
#include "cvi_ae_comm.h"
#include "cvi_awb_comm.h"
#include "cvi_comm_isp.h"
#include "cvi_comm_sns.h"
#include "cvi_ae.h"
#include "cvi_awb.h"
#include "cvi_isp.h"
#include "cvi_bin.h"
#include "cvi_sns_ctrl.h"
#include "cvi_venc.h"
#include "sample_comm.h"
#include "ae_test.h"

static SAMPLE_VI_CONFIG_S g_stViConfig;
static SAMPLE_INI_CFG_S g_stIniCfg;
static bool gc2093_photo_mode;
static bool gc2093_raw_mode;
static unsigned int gc2093_video_seconds;
static bool gc2093_service_mode;
static int gc2093_service_fd = -1;
static bool gc2093_isp_debug;
static const char *gc2093_isp_profile;
static ISP_EXPOSURE_ATTR_S gc2093_original_exposure;
static ISP_SHARPEN_ATTR_S gc2093_original_sharpen;
static ISP_PRESHARPEN_ATTR_S gc2093_original_presharpen;
static ISP_YNR_ATTR_S gc2093_original_ynr;
static bool gc2093_exposure_changed;
static bool gc2093_sharpen_changed;
static bool gc2093_ynr_changed;
static volatile sig_atomic_t gc2093_photo_stop;
static bool gc2093_vpss_ready;
static SIZE_S camera_input_size = {1920, 1080};
static int gc2093_vpss_start(void);
static int gc2093_camera_stop(void);
static int gc2093_flag_enabled(const char *path);
static void camera_control_profile(int os04a10);
static unsigned int camera_output_fps;

#include "camera_sensor_profile.h"

static int sys_vi_init(void)
{
	MMF_VERSION_S stVersion;
	SAMPLE_INI_CFG_S	   stIniCfg;
	SAMPLE_VI_CONFIG_S stViConfig;

	PIC_SIZE_E enPicSize;
	SIZE_S stSize;
	CVI_S32 s32Ret = CVI_SUCCESS;
	LOG_LEVEL_CONF_S log_conf;

	CVI_SYS_GetVersion(&stVersion);
	SAMPLE_PRT("MMF Version:%s\n", stVersion.version);

	log_conf.enModId = CVI_ID_LOG;
	log_conf.s32Level = CVI_DBG_INFO;
	CVI_LOG_SetLevelConf(&log_conf);

	// Get config from ini if found.
	if (SAMPLE_COMM_VI_ParseIni(&stIniCfg)) {
		SAMPLE_PRT("Parse complete\n");
		if (gc2093_photo_mode)
			return CVI_FAILURE;
	}
	if (gc2093_photo_mode) {
		if (camera_sensor_config(&stIniCfg,
			gc2093_flag_enabled("/sys/module/soph_mipi_rx/parameters/external_sensor_clock"),
			gc2093_flag_enabled("/sys/module/soph_mipi_rx/parameters/skip_sensor_reset")) != 0)
			return CVI_FAILURE;
		const char *tuning = stIniCfg.enSnsType[0] == OV_OS04A10_MIPI_4M_1440P_30FPS_12BIT ?
			"/opt/gc2093-test/os04a10-tuning.bin" : "/opt/gc2093-test/gc2093-tuning.bin";
		camera_control_profile(stIniCfg.enSnsType[0] == OV_OS04A10_MIPI_4M_1440P_30FPS_12BIT);
		if (CVI_BIN_SetBinName(WDR_MODE_NONE, tuning) != CVI_SUCCESS)
			return CVI_FAILURE;
	}

	//Set sensor number
	CVI_VI_SetDevNum(stIniCfg.devNum);
	/************************************************
	 * step1:  Config VI
	 ************************************************/
	s32Ret = SAMPLE_COMM_VI_IniToViCfg(&stIniCfg, &stViConfig);
	if (s32Ret != CVI_SUCCESS)
		return s32Ret;

	if (gc2093_photo_mode) {
		stViConfig.astViInfo[0].stChnInfo.enPixFormat = PIXEL_FORMAT_NV21;
		stViConfig.astViInfo[0].stChnInfo.enCompressMode = COMPRESS_MODE_NONE;
		stViConfig.astViInfo[0].stPipeInfo.enMastPipeMode = VI_OFFLINE_VPSS_ONLINE;
	}

	memcpy(&g_stViConfig, &stViConfig, sizeof(SAMPLE_VI_CONFIG_S));
	memcpy(&g_stIniCfg, &stIniCfg, sizeof(SAMPLE_INI_CFG_S));

	/************************************************
	 * step2:  Get input size
	 ************************************************/
	s32Ret = SAMPLE_COMM_VI_GetSizeBySensor(stIniCfg.enSnsType[0], &enPicSize);
	if (s32Ret != CVI_SUCCESS) {
		CVI_TRACE_LOG(CVI_DBG_ERR, "SAMPLE_COMM_VI_GetSizeBySensor failed with %#x\n", s32Ret);
		return s32Ret;
	}

	s32Ret = SAMPLE_COMM_SYS_GetPicSize(enPicSize, &stSize);
	if (s32Ret != CVI_SUCCESS) {
		CVI_TRACE_LOG(CVI_DBG_ERR, "SAMPLE_COMM_SYS_GetPicSize failed with %#x\n", s32Ret);
		return s32Ret;
	}
	camera_input_size = stSize;

	/************************************************
	 * step3:  Init modules
	 ************************************************/
	s32Ret = SAMPLE_PLAT_SYS_INIT(stSize);
	if (s32Ret != CVI_SUCCESS) {
		CVI_TRACE_LOG(CVI_DBG_ERR, "sys init failed. s32Ret: 0x%x !\n", s32Ret);
		return s32Ret;
	}

	if (gc2093_photo_mode) {
		VI_VPSS_MODE_S vi_mode = {0};
		VPSS_MODE_S vpss_mode = {0};

		vi_mode.aenMode[0] = VI_OFFLINE_VPSS_ONLINE;
		vpss_mode.enMode = VPSS_MODE_DUAL;
		vpss_mode.aenInput[0] = VPSS_INPUT_ISP;
		vpss_mode.aenInput[1] = VPSS_INPUT_MEM;
		if (CVI_SYS_SetVIVPSSMode(&vi_mode) != CVI_SUCCESS ||
			CVI_SYS_SetVPSSModeEx(&vpss_mode) != CVI_SUCCESS) {
			SAMPLE_COMM_SYS_Exit();
			return CVI_FAILURE;
		}
		if (gc2093_vpss_start() != 0) {
			SAMPLE_COMM_SYS_Exit();
			return CVI_FAILURE;
		}
		gc2093_vpss_ready = true;
	}
	s32Ret = SAMPLE_PLAT_VI_INIT(&stViConfig);
	if (s32Ret != CVI_SUCCESS) {
		CVI_TRACE_LOG(CVI_DBG_ERR, "vi init failed. s32Ret: 0x%x !\n", s32Ret);
		if (gc2093_photo_mode)
			gc2093_camera_stop();
		return s32Ret;
	}

	return CVI_SUCCESS;
}

static void sys_vi_deinit(void)
{
	SAMPLE_COMM_VI_DestroyIsp(&g_stViConfig);

	SAMPLE_COMM_VI_DestroyVi(&g_stViConfig);

	SAMPLE_COMM_SYS_Exit();
}

static CVI_S32 _vi_get_chn_frame(CVI_U8 chn)
{
	VIDEO_FRAME_INFO_S stVideoFrame;
	VI_CROP_INFO_S crop_info = {0};

	if (CVI_VI_GetChnFrame(0, chn, &stVideoFrame, 3000) == 0) {
		FILE *output;
		size_t image_size = stVideoFrame.stVFrame.u32Length[0] + stVideoFrame.stVFrame.u32Length[1]
				  + stVideoFrame.stVFrame.u32Length[2];
		CVI_VOID *vir_addr;
		CVI_U32 plane_offset, u32LumaSize, u32ChromaSize;
		CVI_CHAR img_name[128] = {0, };

		CVI_TRACE_LOG(CVI_DBG_WARN, "width: %d, height: %d, total_buf_length: %zu\n",
			   stVideoFrame.stVFrame.u32Width,
			   stVideoFrame.stVFrame.u32Height, image_size);

		snprintf(img_name, sizeof(img_name), "sample_%d.yuv", chn);

		output = fopen(img_name, "wb");
		if (output == NULL) {
			memset(img_name, 0x0, sizeof(img_name));
			snprintf(img_name, sizeof(img_name), "/mnt/data/sample_%d.yuv", chn);
			output = fopen(img_name, "wb");
			if (output == NULL) {
				CVI_VI_ReleaseChnFrame(0, chn, &stVideoFrame);
				CVI_TRACE_LOG(CVI_DBG_ERR, "fopen fail\n");
				return CVI_FAILURE;
			}
		}

		u32LumaSize =  stVideoFrame.stVFrame.u32Stride[0] * stVideoFrame.stVFrame.u32Height;
		u32ChromaSize =  stVideoFrame.stVFrame.u32Stride[1] * stVideoFrame.stVFrame.u32Height / 2;
		CVI_VI_GetChnCrop(0, chn, &crop_info);
		if (crop_info.bEnable) {
			u32LumaSize = ALIGN((crop_info.stCropRect.u32Width * 8 + 7) >> 3, DEFAULT_ALIGN) *
				ALIGN(crop_info.stCropRect.u32Height, 2);
			u32ChromaSize = (ALIGN(((crop_info.stCropRect.u32Width >> 1) * 8 + 7) >> 3, DEFAULT_ALIGN) *
				ALIGN(crop_info.stCropRect.u32Height, 2)) >> 1;
		}
		vir_addr = CVI_SYS_Mmap(stVideoFrame.stVFrame.u64PhyAddr[0], image_size);
		CVI_SYS_IonInvalidateCache(stVideoFrame.stVFrame.u64PhyAddr[0], vir_addr, image_size);
		plane_offset = 0;
		for (int i = 0; i < 3; i++) {
			if (stVideoFrame.stVFrame.u32Length[i] != 0) {
				stVideoFrame.stVFrame.pu8VirAddr[i] = vir_addr + plane_offset;
				plane_offset += stVideoFrame.stVFrame.u32Length[i];
				CVI_TRACE_LOG(CVI_DBG_WARN,
					   "plane(%d): paddr(%#"PRIx64") vaddr(%p) stride(%d) length(%d)\n",
					   i, stVideoFrame.stVFrame.u64PhyAddr[i],
					   stVideoFrame.stVFrame.pu8VirAddr[i],
					   stVideoFrame.stVFrame.u32Stride[i],
					   stVideoFrame.stVFrame.u32Length[i]);
				fwrite((void *)stVideoFrame.stVFrame.pu8VirAddr[i]
					, (i == 0) ? u32LumaSize : u32ChromaSize, 1, output);
			}
		}
		CVI_SYS_Munmap(vir_addr, image_size);

		if (CVI_VI_ReleaseChnFrame(0, chn, &stVideoFrame) != 0)
			CVI_TRACE_LOG(CVI_DBG_ERR, "CVI_VI_ReleaseChnFrame NG\n");

		fclose(output);
		return CVI_SUCCESS;
	}
	CVI_TRACE_LOG(CVI_DBG_ERR, "CVI_VI_GetChnFrame NG\n");
	return CVI_FAILURE;
}

static void gc2093_photo_signal(int signal_number)
{
	(void)signal_number;
	gc2093_photo_stop = 1;
}

static int gc2093_flag_enabled(const char *path)
{
	FILE *input = fopen(path, "r");
	int value;

	if (!input)
		return -1;
	value = fgetc(input);
	fclose(input);
	if (value == 'Y' || value == '1')
		return 1;
	if (value == 'N' || value == '0')
		return 0;
	fprintf(stderr, "Invalid camera driver parameter: %s\n", path);
	return -1;
}

static void gc2093_diagnostics(void)
{
	const char *paths[] = {"/proc/mipi-rx", "/proc/cvitek/vi", "/proc/cvitek/vpss"};
	char buffer[512];
	unsigned int index;

	fflush(stdout);
	for (index = 0; index < sizeof(paths) / sizeof(paths[0]); index++) {
		FILE *input = fopen(paths[index], "r");

		if (!input)
			continue;
		fprintf(stderr, "\nCamera diagnostic: %s\n", paths[index]);
		while (fgets(buffer, sizeof(buffer), input))
			fputs(buffer, stderr);
		fclose(input);
	}
}

static unsigned char gc2093_byte(int value)
{
	return value < 0 ? 0 : value > 255 ? 255 : value;
}

static int gc2093_save_ppm(const char *path, VIDEO_FRAME_INFO_S *frame)
{
	VIDEO_FRAME_S *video = &frame->stVFrame;
	unsigned char *planes[3] = {NULL, NULL, NULL};
	unsigned char *row = NULL;
	FILE *output = NULL;
	int result = -1;
	unsigned int plane, column, line;
	bool semiplanar = video->enPixelFormat == PIXEL_FORMAT_NV21;
	unsigned int plane_count = semiplanar ? 2 : 3;

	if ((!semiplanar && video->enPixelFormat != PIXEL_FORMAT_YUV_PLANAR_420) ||
		video->enCompressMode != COMPRESS_MODE_NONE || video->u32Width != 1920 ||
		video->u32Height != 1080) {
		fprintf(stderr, "Expected uncompressed 1920x1080 YUV420/NV21, received format=%d, size=%ux%u.\n",
			video->enPixelFormat, video->u32Width, video->u32Height);
		return -1;
	}
	for (plane = 0; plane < plane_count; plane++) {
		unsigned int width = plane == 0 || semiplanar ? video->u32Width : video->u32Width / 2;
		unsigned int height = plane == 0 ? video->u32Height : video->u32Height / 2;
		if (video->u32Stride[plane] < width ||
			(uint64_t)video->u32Stride[plane] * height > video->u32Length[plane])
			goto cleanup;
		planes[plane] = CVI_SYS_Mmap(video->u64PhyAddr[plane], video->u32Length[plane]);
		if (!planes[plane] || planes[plane] == (void *)-1) {
			planes[plane] = NULL;
			goto cleanup;
		}
		if (CVI_SYS_IonInvalidateCache(video->u64PhyAddr[plane], planes[plane],
			video->u32Length[plane]) != CVI_SUCCESS)
			goto cleanup;
	}
	row = malloc(video->u32Width * 3);
	if (!row)
		goto cleanup;
	output = fopen(path, "wx");
	if (!output) {
		perror(path);
		goto cleanup;
	}
	if (fprintf(output, "P6\n%u %u\n255\n", video->u32Width, video->u32Height) < 0)
		goto cleanup;
	for (line = 0; line < video->u32Height && !gc2093_photo_stop; line++) {
		for (column = 0; column < video->u32Width; column++) {
			unsigned int chroma_offset = (line / 2) * video->u32Stride[1] +
				(semiplanar ? (column / 2) * 2 : column / 2);
			int luma = planes[0][line * video->u32Stride[0] + column] - 16;
			int chroma_u = planes[1][chroma_offset + (semiplanar ? 1 : 0)] - 128;
			int chroma_v = semiplanar ? planes[1][chroma_offset] - 128 :
				planes[2][(line / 2) * video->u32Stride[2] + column / 2] - 128;
			row[column * 3] = gc2093_byte((298 * luma + 409 * chroma_v + 128) >> 8);
			row[column * 3 + 1] = gc2093_byte((298 * luma - 100 * chroma_u - 208 * chroma_v + 128) >> 8);
			row[column * 3 + 2] = gc2093_byte((298 * luma + 516 * chroma_u + 128) >> 8);
		}
		if (fwrite(row, 3, video->u32Width, output) != video->u32Width)
			goto cleanup;
	}
	if (gc2093_photo_stop || fflush(output) != 0 || fsync(fileno(output)) != 0)
		goto cleanup;
	result = 0;
cleanup:
	if (output) {
		if (fclose(output) != 0)
			result = -1;
		if (result != 0)
			unlink(path);
	}
	free(row);
	for (plane = 0; plane < 3; plane++)
		if (planes[plane])
			CVI_SYS_Munmap(planes[plane], video->u32Length[plane]);
	return result;
}

static int gc2093_vpss_start(void)
{
	VPSS_GRP_ATTR_S group = {0};
	VPSS_CHN_ATTR_S channels[VPSS_MAX_PHY_CHN_NUM] = {0};
	CVI_BOOL enabled[VPSS_MAX_PHY_CHN_NUM] = {CVI_TRUE};

	group.stFrameRate.s32SrcFrameRate = -1;
	group.stFrameRate.s32DstFrameRate = -1;
	group.enPixelFormat = PIXEL_FORMAT_NV21;
	group.u32MaxW = camera_input_size.u32Width;
	group.u32MaxH = camera_input_size.u32Height;
	group.u8VpssDev = 0;
	channels[0].u32Width = 1920;
	channels[0].u32Height = 1080;
	channels[0].enVideoFormat = VIDEO_FORMAT_LINEAR;
	channels[0].enPixelFormat = PIXEL_FORMAT_NV21;
	channels[0].stFrameRate.s32SrcFrameRate = -1;
	channels[0].stFrameRate.s32DstFrameRate = -1;
	channels[0].u32Depth = 2;
	channels[0].stAspectRatio.enMode = ASPECT_RATIO_NONE;
	if (SAMPLE_COMM_VPSS_Init(0, enabled, &group, channels) != CVI_SUCCESS)
		return -1;
	if (SAMPLE_COMM_VPSS_Start(0, enabled, &group, channels) != CVI_SUCCESS) {
		CVI_VPSS_DestroyGrp(0);
		return -1;
	}
	return 0;
}

static int gc2093_sdk_check(CVI_S32 result, const char *operation)
{
	if (result != CVI_SUCCESS)
		fprintf(stderr, "%s failed: 0x%08x.\n", operation, (unsigned int)result);
	return result;
}

static int gc2093_isp_profile_apply(void)
{
	if (!gc2093_isp_profile || strcmp(gc2093_isp_profile, "diagnostic") == 0 ||
		strcmp(gc2093_isp_profile, "control") == 0)
		return 0;
	printf("Experimental ISP profile: %s; settings restored at shutdown.\n", gc2093_isp_profile);
	if (strcmp(gc2093_isp_profile, "low-gain") == 0) {
		ISP_EXPOSURE_ATTR_S exposure;

		printf("Manual reference: 33000 us, 4x sensor gain, 1x digital/ISP gain; "
			"not an automatic gain cap. Bright scenes may overexpose.\n");
		if (gc2093_sdk_check(CVI_ISP_GetExposureAttr(0, &gc2093_original_exposure),
			"ISP GetExposureAttr") != CVI_SUCCESS)
			return -1;
		exposure = gc2093_original_exposure;
		exposure.bByPass = CVI_FALSE;
		exposure.enOpType = OP_TYPE_MANUAL;
		exposure.stManual.enGainType = AE_TYPE_GAIN;
		exposure.stManual.enExpTimeOpType = OP_TYPE_MANUAL;
		exposure.stManual.enAGainOpType = OP_TYPE_MANUAL;
		exposure.stManual.enDGainOpType = OP_TYPE_MANUAL;
		exposure.stManual.enISPDGainOpType = OP_TYPE_MANUAL;
		exposure.stManual.u32ExpTime = 33000;
		exposure.stManual.u32AGain = 4096;
		exposure.stManual.u32DGain = 1024;
		exposure.stManual.u32ISPDGain = 1024;
		gc2093_exposure_changed = true;
		return gc2093_sdk_check(CVI_ISP_SetExposureAttr(0, &exposure), "ISP SetExposureAttr");
	}
	if (strcmp(gc2093_isp_profile, "no-sharpen") == 0) {
		ISP_SHARPEN_ATTR_S sharpen;
		ISP_PRESHARPEN_ATTR_S presharpen;

		if (gc2093_sdk_check(CVI_ISP_GetSharpenAttr(0, &gc2093_original_sharpen),
			"ISP GetSharpenAttr") != CVI_SUCCESS ||
			gc2093_sdk_check(CVI_ISP_GetPreSharpenAttr(0, &gc2093_original_presharpen),
			"ISP GetPreSharpenAttr") != CVI_SUCCESS)
			return -1;
		sharpen = gc2093_original_sharpen;
		presharpen = gc2093_original_presharpen;
		sharpen.Enable = CVI_FALSE;
		presharpen.Enable = CVI_FALSE;
		gc2093_sharpen_changed = true;
		if (gc2093_sdk_check(CVI_ISP_SetSharpenAttr(0, &sharpen), "ISP SetSharpenAttr") != CVI_SUCCESS ||
			gc2093_sdk_check(CVI_ISP_SetPreSharpenAttr(0, &presharpen), "ISP SetPreSharpenAttr") != CVI_SUCCESS)
			return -1;
		return 0;
	}
	fprintf(stderr, "Unknown ISP profile: %s.\n", gc2093_isp_profile);
	return -1;
}

static int gc2093_isp_profile_restore(void)
{
	int result = 0;

	if (gc2093_exposure_changed) {
		if (gc2093_sdk_check(CVI_ISP_SetExposureAttr(0, &gc2093_original_exposure),
			"ISP restore exposure") != CVI_SUCCESS)
			result = -1;
		gc2093_exposure_changed = false;
	}
	if (gc2093_sharpen_changed) {
		if (gc2093_sdk_check(CVI_ISP_SetSharpenAttr(0, &gc2093_original_sharpen),
			"ISP restore sharpen") != CVI_SUCCESS)
			result = -1;
		if (gc2093_sdk_check(CVI_ISP_SetPreSharpenAttr(0, &gc2093_original_presharpen),
			"ISP restore presharpen") != CVI_SUCCESS)
			result = -1;
		gc2093_sharpen_changed = false;
	}
	if (gc2093_ynr_changed) {
		if (gc2093_sdk_check(CVI_ISP_SetYNRAttr(0, &gc2093_original_ynr),
			"ISP restore YNR") != CVI_SUCCESS)
			result = -1;
		gc2093_ynr_changed = false;
	}
	return result;
}

static int gc2093_camera_stop(void)
{
	int result = gc2093_isp_profile_restore();

	if (gc2093_sdk_check(SAMPLE_COMM_VI_DestroyIsp(&g_stViConfig), "Destroy ISP") != CVI_SUCCESS)
		result = -1;
	/* The online-VPSS sample teardown skips this call, leaking VI_DMA_BUF. */
	if (gc2093_sdk_check(CVI_VI_DisableChn(0, 0), "VI DisableChn") != CVI_SUCCESS)
		result = -1;
	if (gc2093_vpss_ready) {
		if (gc2093_sdk_check(CVI_VPSS_DisableChn(0, 0), "VPSS DisableChn") != CVI_SUCCESS)
			result = -1;
		if (gc2093_sdk_check(CVI_VPSS_StopGrp(0), "VPSS StopGrp") != CVI_SUCCESS)
			result = -1;
		if (gc2093_sdk_check(CVI_VPSS_DestroyGrp(0), "VPSS DestroyGrp") != CVI_SUCCESS)
			result = -1;
		gc2093_vpss_ready = false;
	}
	if (gc2093_sdk_check(SAMPLE_COMM_VI_DestroyVi(&g_stViConfig), "Destroy VI") != CVI_SUCCESS)
		result = -1;
	if (gc2093_sdk_check(CVI_SYS_Exit(), "SYS Exit") != CVI_SUCCESS)
		result = -1;
	if (gc2093_sdk_check(CVI_VB_Exit(), "VB Exit") != CVI_SUCCESS)
		result = -1;
	return result;
}

static int64_t gc2093_monotonic_us(void)
{
	struct timespec now;

	if (clock_gettime(CLOCK_MONOTONIC, &now) != 0) {
		perror("clock_gettime");
		return -1;
	}
	return (int64_t)now.tv_sec * 1000000 + now.tv_nsec / 1000;
}

static int gc2093_isp_report(bool full)
{
	ISP_EXP_INFO_S info = {0};

	if (gc2093_sdk_check(CVI_ISP_QueryExposureInfo(0, &info), "ISP QueryExposureInfo") != CVI_SUCCESS)
		return -1;
	printf("ISP exposure: time=%u us, ISO=%u, AGain=%u, DGain=%u, ISPDGain=%u, "
		"average_luma=%u, exposure_max=%d, fps_raw=%u\n",
		info.u32ExpTime, info.u32ISO, info.u32AGain, info.u32DGain, info.u32ISPDGain,
		info.u8AveLum, info.bExposureIsMAX, info.u32Fps);
	if (full) {
		ISP_EXPOSURE_ATTR_S exposure = {0};
		ISP_NR_ATTR_S bnr = {0};
		ISP_TNR_ATTR_S tnr = {0};
		ISP_YNR_ATTR_S ynr = {0};
		ISP_CNR_ATTR_S cnr = {0};
		ISP_SHARPEN_ATTR_S sharpen = {0};
		ISP_PRESHARPEN_ATTR_S presharpen = {0};

		if (gc2093_sdk_check(CVI_ISP_GetExposureAttr(0, &exposure), "ISP GetExposureAttr") != CVI_SUCCESS ||
			gc2093_sdk_check(CVI_ISP_GetNRAttr(0, &bnr), "ISP GetNRAttr") != CVI_SUCCESS ||
			gc2093_sdk_check(CVI_ISP_GetTNRAttr(0, &tnr), "ISP GetTNRAttr") != CVI_SUCCESS ||
			gc2093_sdk_check(CVI_ISP_GetYNRAttr(0, &ynr), "ISP GetYNRAttr") != CVI_SUCCESS ||
			gc2093_sdk_check(CVI_ISP_GetCNRAttr(0, &cnr), "ISP GetCNRAttr") != CVI_SUCCESS ||
			gc2093_sdk_check(CVI_ISP_GetSharpenAttr(0, &sharpen), "ISP GetSharpenAttr") != CVI_SUCCESS ||
			gc2093_sdk_check(CVI_ISP_GetPreSharpenAttr(0, &presharpen), "ISP GetPreSharpenAttr") != CVI_SUCCESS)
			return -1;
		printf("ISP AE: bypass=%d, mode=%d, AE_mode=%d, exposure_range=%u..%u, "
			"AGain_range=%u..%u, DGain_range=%u..%u, ISPDGain_range=%u..%u\n",
			exposure.bByPass, exposure.enOpType, exposure.stAuto.enAEMode,
			exposure.stAuto.stExpTimeRange.u32Min, exposure.stAuto.stExpTimeRange.u32Max,
			exposure.stAuto.stAGainRange.u32Min, exposure.stAuto.stAGainRange.u32Max,
			exposure.stAuto.stDGainRange.u32Min, exposure.stAuto.stDGainRange.u32Max,
			exposure.stAuto.stISPDGainRange.u32Min, exposure.stAuto.stISPDGainRange.u32Max);
		printf("ISP modules: BNR=%d(mode=%d), TNR=%d(mode=%d,tuning=%d), "
			"YNR=%d(mode=%d,tuning=%u), CNR=%d(mode=%d), "
			"sharpen=%d(mode=%d,tuning=%u,noise_suppress=%d)\n",
			bnr.Enable, bnr.enOpType, tnr.Enable, tnr.enOpType, tnr.TuningMode,
			ynr.Enable, ynr.enOpType, ynr.TuningMode, cnr.Enable, cnr.enOpType,
			sharpen.Enable, sharpen.enOpType, sharpen.TuningMode, sharpen.NoiseSuppressEnable);
		printf("ISP auto strength endpoints: BNR=%u..%u, TNR=%u..%u, "
			"YNR=%u..%u, CNR=%u..%u, sharpen=%u..%u\n",
			bnr.stAuto.NoiseSuppressStr[0], bnr.stAuto.NoiseSuppressStr[ISP_AUTO_ISO_STRENGTH_NUM - 1],
			tnr.stAuto.TnrStrength0[0], tnr.stAuto.TnrStrength0[ISP_AUTO_ISO_STRENGTH_NUM - 1],
			ynr.stAuto.NoiseSuppressStr[0], ynr.stAuto.NoiseSuppressStr[ISP_AUTO_ISO_STRENGTH_NUM - 1],
			cnr.stAuto.CnrStr[0], cnr.stAuto.CnrStr[ISP_AUTO_ISO_STRENGTH_NUM - 1],
			sharpen.stAuto.GlobalGain[0], sharpen.stAuto.GlobalGain[ISP_AUTO_ISO_STRENGTH_NUM - 1]);
		printf("ISP presharpen: enabled=%d, mode=%d, noise_suppress=%d, gain=%u..%u\n",
			presharpen.Enable, presharpen.enOpType, presharpen.NoiseSuppressEnable,
			presharpen.stAuto.GlobalGain[0], presharpen.stAuto.GlobalGain[ISP_AUTO_ISO_STRENGTH_NUM - 1]);
		printf("GC2093 tuning file present: %s\n",
			access("/opt/gc2093-test/gc2093-tuning.bin", R_OK) == 0 ? "yes" : "no (SDK defaults)");
	}
	fflush(stdout);
	return 0;
}

#include "gc2093_control.h"
#include "gc2093_snapshot.h"

static int gc2093_record(const char *path, unsigned int seconds)
{
	VENC_CHN_ATTR_S attributes = {0};
	VENC_RECV_PIC_PARAM_S receive = {.s32RecvPicNum = -1};
	VENC_H264_VUI_S vui = {0};
	VENC_PACK_S *packs = NULL;
	CVI_U32 capacity = 0;
	FILE *output = NULL;
	bool created = false, receiving = false, bound = false;
	int result = -1, encoder_fd, control_fd = -1;
	unsigned int frames = 0, gaps = 0;
	uint64_t first_pts = 0, last_pts = 0, bytes = 0;
	int64_t first_time = 0, last_time = 0;

	output = gc2093_service_mode ? fdopen(gc2093_service_fd, "wb") : fopen(path, "wx");
	if (!output) {
		perror(path);
		return -1;
	}
	if (gc2093_service_mode)
		gc2093_service_fd = -1;
	if (gc2093_isp_debug && gc2093_isp_report(true) != 0)
		goto cleanup;
	attributes.stVencAttr.enType = PT_H264;
	attributes.stVencAttr.u32MaxPicWidth = attributes.stVencAttr.u32PicWidth = 1920;
	attributes.stVencAttr.u32MaxPicHeight = attributes.stVencAttr.u32PicHeight = 1080;
	attributes.stVencAttr.u32BufSize = 2 * 1024 * 1024;
	attributes.stVencAttr.u32Profile = H264E_PROFILE_HIGH;
	attributes.stVencAttr.bByFrame = CVI_TRUE;
	attributes.stVencAttr.bEsBufQueueEn = CVI_TRUE;
	attributes.stVencAttr.bIsoSendFrmEn = CVI_TRUE;
	attributes.stRcAttr.enRcMode = VENC_RC_MODE_H264CBR;
	attributes.stRcAttr.stH264Cbr.u32Gop = camera_output_fps;
	attributes.stRcAttr.stH264Cbr.u32StatTime = 1;
	attributes.stRcAttr.stH264Cbr.u32SrcFrameRate = camera_output_fps;
	attributes.stRcAttr.stH264Cbr.fr32DstFrameRate = camera_output_fps;
	attributes.stRcAttr.stH264Cbr.u32BitRate = 8192;
	attributes.stGopAttr.enGopMode = VENC_GOPMODE_NORMALP;
	attributes.stGopAttr.stNormalP.s32IPQpDelta = 2;
	if (gc2093_sdk_check(CVI_VENC_CreateChn(0, &attributes), "VENC CreateChn") != CVI_SUCCESS)
		goto cleanup;
	created = true;
	if (gc2093_sdk_check(CVI_VENC_GetH264Vui(0, &vui), "VENC GetH264Vui") != CVI_SUCCESS)
		goto cleanup;
	vui.stVuiTimeInfo.timing_info_present_flag = 1;
	vui.stVuiTimeInfo.fixed_frame_rate_flag = 1;
	vui.stVuiTimeInfo.num_units_in_tick = 1;
	vui.stVuiTimeInfo.time_scale = camera_output_fps * 2;
	if (gc2093_sdk_check(CVI_VENC_SetH264Vui(0, &vui), "VENC SetH264Vui") != CVI_SUCCESS)
		goto cleanup;
	encoder_fd = CVI_VENC_GetFd(0);
	if (encoder_fd < 0 || encoder_fd >= FD_SETSIZE) {
		fprintf(stderr, "Invalid VENC descriptor: %d.\n", encoder_fd);
		goto cleanup;
	}
	if (gc2093_sdk_check(SAMPLE_COMM_VPSS_Bind_VENC(0, 0, 0), "VPSS Bind VENC") != CVI_SUCCESS)
		goto cleanup;
	bound = true;
	if (gc2093_sdk_check(CVI_VENC_StartRecvFrame(0, &receive), "VENC StartRecvFrame") != CVI_SUCCESS)
		goto cleanup;
	receiving = true;
	if (gc2093_isp_profile && strcmp(gc2093_isp_profile, "control") == 0) {
		control_fd = gc2093_control_start();
		if (control_fd < 0)
			goto cleanup;
	}
	if (gc2093_service_mode && gc2093_snapshot_start() != 0)
		goto cleanup;
	while (!gc2093_photo_stop) {
		VENC_CHN_STATUS_S status = {0};
		VENC_STREAM_S stream = {0};
		struct timeval timeout = {.tv_sec = 2};
		fd_set read_fds;
		unsigned int index;
		int ready;
		uint64_t pts;
		bool saved = true;

		last_time = gc2093_monotonic_us();
		if (last_time < 0)
			goto cleanup;
		if (frames && last_time - first_time >= (int64_t)seconds * 1000000)
			break;
		FD_ZERO(&read_fds);
		FD_SET(encoder_fd, &read_fds);
		ready = select(encoder_fd + 1, &read_fds, NULL, NULL, &timeout);
		if (ready < 0 && errno == EINTR)
			continue;
		if (ready <= 0) {
			if (ready < 0)
				perror("VENC select");
			else
				fprintf(stderr, "VENC stream stalled for two seconds.\n");
			gc2093_diagnostics();
			goto cleanup;
		}
		if (gc2093_sdk_check(CVI_VENC_QueryStatus(0, &status), "VENC QueryStatus") != CVI_SUCCESS)
			goto cleanup;
		if (!status.u32CurPacks) {
			fprintf(stderr, "VENC signalled readiness without stream packs.\n");
			goto cleanup;
		}
		if (status.u32CurPacks > capacity) {
			VENC_PACK_S *replacement = realloc(packs, (size_t)status.u32CurPacks * sizeof(*packs));

			if (!replacement) {
				perror("VENC pack allocation");
				goto cleanup;
			}
			packs = replacement;
			capacity = status.u32CurPacks;
		}
		stream.pstPack = packs;
		stream.u32PackCount = capacity;
		if (gc2093_sdk_check(CVI_VENC_GetStream(0, &stream, 1000), "VENC GetStream") != CVI_SUCCESS)
			goto cleanup;
		if (!stream.u32PackCount || stream.u32PackCount > capacity) {
			fprintf(stderr, "Invalid encoded packet count: %u.\n", stream.u32PackCount);
			gc2093_sdk_check(CVI_VENC_ReleaseStream(0, &stream), "VENC ReleaseStream");
			goto cleanup;
		}
		pts = stream.pstPack[0].u64PTS;
		if (gc2093_service_mode) {
			unsigned char header[16] = {'G', 'C', '2', '9'};
			uint64_t length = 0;

			for (index = 0; index < stream.u32PackCount; index++) {
				VENC_PACK_S *pack = &stream.pstPack[index];

				if (!pack->pu8Addr || pack->u32Offset > pack->u32Len) {
					saved = false;
					break;
				}
				length += pack->u32Len - pack->u32Offset;
			}
			if (!saved || !length || length > 4 * 1024 * 1024) {
				fprintf(stderr, "Invalid service frame size or packet.\n");
				gc2093_sdk_check(CVI_VENC_ReleaseStream(0, &stream), "VENC ReleaseStream");
				goto cleanup;
			}
			for (index = 0; index < 4; index++)
				header[4 + index] = (length >> (index * 8)) & 0xff;
			for (index = 0; index < 8; index++)
				header[8 + index] = (pts >> (index * 8)) & 0xff;
			if (fwrite(header, 1, sizeof(header), output) != sizeof(header)) {
				perror("Writing service frame header");
				gc2093_sdk_check(CVI_VENC_ReleaseStream(0, &stream), "VENC ReleaseStream");
				goto cleanup;
			}
		}
		for (index = 0; index < stream.u32PackCount; index++) {
			VENC_PACK_S *pack = &stream.pstPack[index];
			size_t length;

			if (!pack->pu8Addr || pack->u32Offset > pack->u32Len) {
				fprintf(stderr, "Invalid encoded packet %u.\n", index);
				saved = false;
				break;
			}
			length = pack->u32Len - pack->u32Offset;
			if (fwrite(pack->pu8Addr + pack->u32Offset, 1, length, output) != length) {
				perror("Writing H.264 stream");
				saved = false;
				break;
			}
			bytes += length;
		}
		if (gc2093_sdk_check(CVI_VENC_ReleaseStream(0, &stream), "VENC ReleaseStream") != CVI_SUCCESS ||
			!saved)
			goto cleanup;
		if (gc2093_service_mode && fflush(output) != 0) {
			perror("Flushing service frame");
			goto cleanup;
		}
		last_time = gc2093_monotonic_us();
		if (last_time < 0)
			goto cleanup;
		if (!frames) {
			first_time = last_time;
			first_pts = pts;
		} else {
			if (pts <= last_pts) {
				fprintf(stderr, "Non-increasing encoded frame timestamp.\n");
				goto cleanup;
			}
			if (pts - last_pts > 50000)
				gaps++;
		}
		last_pts = pts;
		frames++;
		if (control_fd >= 0 && gc2093_control_poll(control_fd) != 0)
			goto cleanup;
		if (gc2093_isp_debug && frames % 30 == 0 && gc2093_isp_report(false) != 0)
			goto cleanup;
	}
	if (!frames) {
		fprintf(stderr, "Recording stopped without any encoded frames.\n");
		goto cleanup;
	}
	if (fflush(output) != 0 || (!gc2093_service_mode && fsync(fileno(output)) != 0)) {
		perror("Flushing H.264 recording");
		goto cleanup;
	}
	result = 0;
cleanup:
	if (gc2093_snapshot_stop() != 0)
		result = -1;
	if (control_fd >= 0 && gc2093_control_stop(control_fd) != 0)
		result = -1;
	if (bound && gc2093_sdk_check(SAMPLE_COMM_VPSS_UnBind_VENC(0, 0, 0), "VPSS UnBind VENC") != CVI_SUCCESS)
		result = -1;
	if (receiving && gc2093_sdk_check(CVI_VENC_StopRecvFrame(0), "VENC StopRecvFrame") != CVI_SUCCESS)
		result = -1;
	if (created && gc2093_sdk_check(CVI_VENC_DestroyChn(0), "VENC DestroyChn") != CVI_SUCCESS)
		result = -1;
	free(packs);
	if (fclose(output) != 0) {
		perror("Closing H.264 recording");
		result = -1;
	}
	if (result != 0) {
		if (!gc2093_service_mode && unlink(path) != 0)
			perror("Removing failed recording");
	} else {
		double pts_fps = last_pts > first_pts ? (frames - 1) * 1000000.0 / (last_pts - first_pts) : 0;
		double delivery_fps = last_time > first_time ? (frames - 1) * 1000000.0 / (last_time - first_time) : 0;

		printf("Saved H.264: %s, 1920x1080, frames=%u, bytes=%"PRIu64
			", PTS fps=%.3f, delivery fps=%.3f, gaps>50ms=%u%s\n",
			path, frames, bytes, pts_fps, delivery_fps, gaps,
			gc2093_photo_stop ? " (stopped by signal)" : "");
		if (frames > 1 && (pts_fps < camera_output_fps - 0.5 ||
			delivery_fps < camera_output_fps - 0.5 || gaps))
			fprintf(stderr, "Recording saved, but full %ufps was not achieved.\n", camera_output_fps);
	}
	return result;
}

static int gc2093_raw_capture(const char *path)
{
	VIDEO_FRAME_INFO_S frames[2] = {0};
	VI_DUMP_ATTR_S dump = {0};
	ISP_SNS_OBJ_S *sensor = SAMPLE_COMM_ISP_GetSnsObj(0);
	void *memory = NULL;
	FILE *output = NULL;
	int result = -1;
	CVI_S32 frame_result;
	int exposure_high, exposure_low, frame_high, frame_low, exposure;
	bool exposure_changed = false;

	if (!sensor || !sensor->pfnReadReg || !sensor->pfnWriteReg)
		return -1;
	exposure_high = sensor->pfnReadReg(0, 0x0003);
	exposure_low = sensor->pfnReadReg(0, 0x0004);
	frame_high = sensor->pfnReadReg(0, 0x0041);
	frame_low = sensor->pfnReadReg(0, 0x0042);
	if (exposure_high < 0 || exposure_low < 0 || frame_high < 0 || frame_low < 0)
		return -1;
	exposure = ((frame_high << 8) | frame_low) / 2;
	if (exposure < 1 || exposure > 0x1fff)
		return -1;
	exposure_changed = true;
	if (sensor->pfnWriteReg(0, 0x0003, exposure >> 8) != CVI_SUCCESS ||
		sensor->pfnWriteReg(0, 0x0004, exposure & 0xff) != CVI_SUCCESS)
		goto disable_dump;
	printf("Software RAW reference exposure: %d lines; original exposure restored afterwards.\n", exposure);
	dump.bEnable = CVI_TRUE;
	dump.enDumpType = VI_DUMP_TYPE_RAW;
	frames[0].stVFrame.enPixelFormat = PIXEL_FORMAT_RGB_BAYER_12BPP;
	if (CVI_VI_SetPipeDumpAttr(0, &dump) != CVI_SUCCESS)
		goto disable_dump;
	frame_result = CVI_VI_GetPipeFrame(0, frames, 10000);
	if (frame_result != CVI_SUCCESS) {
		fprintf(stderr, "GC2093 RAW capture failed: 0x%08x.\n", (unsigned int)frame_result);
		gc2093_diagnostics();
		goto disable_dump;
	}
	if (gc2093_photo_stop)
		goto release_frame;
	if (!frames[0].stVFrame.u32Length[0] || !frames[0].stVFrame.u64PhyAddr[0])
		goto release_frame;
	memory = CVI_SYS_Mmap(frames[0].stVFrame.u64PhyAddr[0], frames[0].stVFrame.u32Length[0]);
	if (!memory || memory == (void *)-1) {
		memory = NULL;
		goto release_frame;
	}
	if (CVI_SYS_IonInvalidateCache(frames[0].stVFrame.u64PhyAddr[0], memory,
		frames[0].stVFrame.u32Length[0]) != CVI_SUCCESS)
		goto release_frame;
	output = fopen(path, "wx");
	if (!output)
		goto release_frame;
	if (fwrite(memory, 1, frames[0].stVFrame.u32Length[0], output) == frames[0].stVFrame.u32Length[0] &&
		fflush(output) == 0 && fsync(fileno(output)) == 0)
		result = 0;
	if (fclose(output) != 0)
		result = -1;
	if (result != 0)
		unlink(path);
	else
		printf("RAW diagnostic saved: %s, %ux%u, bytes=%u, stride=%u, Bayer=%d\n", path,
			frames[0].stVFrame.u32Width, frames[0].stVFrame.u32Height,
			frames[0].stVFrame.u32Length[0], frames[0].stVFrame.u32Stride[0],
			frames[0].stVFrame.enBayerFormat);
release_frame:
	if (memory)
		CVI_SYS_Munmap(memory, frames[0].stVFrame.u32Length[0]);
	if (CVI_VI_ReleasePipeFrame(0, frames) != CVI_SUCCESS)
		result = -1;
disable_dump:
	dump.bEnable = CVI_FALSE;
	CVI_VI_SetPipeDumpAttr(0, &dump);
	if (exposure_changed) {
		if (sensor->pfnWriteReg(0, 0x0003, exposure_high) != CVI_SUCCESS ||
			sensor->pfnWriteReg(0, 0x0004, exposure_low) != CVI_SUCCESS) {
			fprintf(stderr, "Failed to restore original RAW exposure.\n");
			result = -1;
		}
	}
	return result;
}

static int gc2093_photo(const char *config, const char *path)
{
	VIDEO_FRAME_INFO_S frame;
	VI_CHN_ATTR_S channel;
	int result = EXIT_FAILURE;
	int lock_fd;
	unsigned int warmup;

	if (geteuid() != 0 || access(config, R_OK) != 0 ||
		(!gc2093_service_mode && access(path, F_OK) == 0)) {
		fprintf(stderr, "Run as root with a readable config and a new output path.\n");
		return EXIT_FAILURE;
	}
	lock_fd = open("/tmp/gc2093-photo.lock", O_CREAT | O_RDWR, 0600);
	if (lock_fd < 0)
		return EXIT_FAILURE;
	if (flock(lock_fd, LOCK_EX | LOCK_NB) != 0) {
		fprintf(stderr, "Another GC2093 photo process is running.\n");
		close(lock_fd);
		return EXIT_FAILURE;
	}
	gc2093_photo_mode = true;
	signal(SIGINT, gc2093_photo_signal);
	signal(SIGTERM, gc2093_photo_signal);
	if (SAMPLE_COMM_SNS_SetIniPath(config) != CVI_SUCCESS || sys_vi_init() != CVI_SUCCESS)
		goto unlock;
	signal(SIGINT, gc2093_photo_signal);
	signal(SIGTERM, gc2093_photo_signal);
	if (CVI_VI_GetChnAttr(0, 0, &channel) != CVI_SUCCESS)
		goto stop_camera;
	channel.u32Depth = 2;
	channel.enPixelFormat = PIXEL_FORMAT_NV21;
	channel.enCompressMode = COMPRESS_MODE_NONE;
	if (CVI_VI_SetChnAttr(0, 0, &channel) != CVI_SUCCESS ||
		CVI_VI_GetChnAttr(0, 0, &channel) != CVI_SUCCESS)
		goto stop_camera;
	if (channel.u32Depth != 2 || channel.enPixelFormat != PIXEL_FORMAT_NV21 ||
		channel.enCompressMode != COMPRESS_MODE_NONE) {
		fprintf(stderr, "VI channel attributes did not take effect: format=%d compression=%d depth=%u.\n",
			channel.enPixelFormat, channel.enCompressMode, channel.u32Depth);
		gc2093_diagnostics();
		goto stop_camera;
	}
	if (gc2093_raw_mode) {
		result = gc2093_raw_capture(path) == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
		goto stop_camera;
	}
	if (gc2093_isp_profile_apply() != 0)
		goto stop_camera;
	for (warmup = 0; warmup < 30 && !gc2093_photo_stop; warmup++) {
		CVI_S32 frame_result = CVI_VPSS_GetChnFrame(0, 0, &frame, warmup == 0 ? 10000 : 2000);
		if (frame_result != CVI_SUCCESS) {
			fprintf(stderr, "GC2093 VPSS frame %u failed: 0x%08x.\n", warmup, (unsigned int)frame_result);
			gc2093_diagnostics();
			goto stop_camera;
		}
		if (CVI_VPSS_ReleaseChnFrame(0, 0, &frame) != CVI_SUCCESS)
			goto stop_camera;
	}
	if (gc2093_video_seconds) {
		if (!gc2093_photo_stop)
			result = gc2093_record(path, gc2093_video_seconds) == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
		goto stop_camera;
	}
	if (gc2093_photo_stop || CVI_VPSS_GetChnFrame(0, 0, &frame, 2000) != CVI_SUCCESS)
		goto stop_camera;
	if (gc2093_save_ppm(path, &frame) == 0)
		result = EXIT_SUCCESS;
	if (CVI_VPSS_ReleaseChnFrame(0, 0, &frame) != CVI_SUCCESS)
		result = EXIT_FAILURE;
stop_camera:
	if (gc2093_camera_stop() != 0)
		result = EXIT_FAILURE;
	if (result == EXIT_SUCCESS && !gc2093_raw_mode && !gc2093_video_seconds)
		printf("Saved 1920x1080 RGB PPM: %s\n", path);
unlock:
	close(lock_fd);
	return result;
}

static long diff_in_us(struct timespec t1, struct timespec t2)
{
	struct timespec diff;

	if (t2.tv_nsec-t1.tv_nsec < 0) {
		diff.tv_sec  = t2.tv_sec - t1.tv_sec - 1;
		diff.tv_nsec = t2.tv_nsec - t1.tv_nsec + 1000000000;
	} else {
		diff.tv_sec  = t2.tv_sec - t1.tv_sec;
		diff.tv_nsec = t2.tv_nsec - t1.tv_nsec;
	}
	return (diff.tv_sec * 1000000.0 + diff.tv_nsec / 1000.0);
}

static void ViConfigReInit(SAMPLE_VI_CONFIG_S *p_stViConfig, SAMPLE_INI_CFG_S *p_stIniCfg)
{
	int s32WorkSnsId = 0;

	for (s32WorkSnsId = 0; s32WorkSnsId < p_stIniCfg->devNum; s32WorkSnsId++) {
		p_stViConfig->s32WorkingViNum					= 1 + s32WorkSnsId;
		p_stViConfig->as32WorkingViId[s32WorkSnsId]			= s32WorkSnsId;
		p_stViConfig->astViInfo[s32WorkSnsId].stSnsInfo.enSnsType	=
			p_stIniCfg->enSnsType[s32WorkSnsId];
		p_stViConfig->astViInfo[s32WorkSnsId].stSnsInfo.MipiDev		=
			p_stIniCfg->MipiDev[s32WorkSnsId];
		p_stViConfig->astViInfo[s32WorkSnsId].stSnsInfo.s32BusId	=
			p_stIniCfg->s32BusId[s32WorkSnsId];
		p_stViConfig->astViInfo[s32WorkSnsId].stSnsInfo.as16LaneId[0]   =
			p_stIniCfg->as16LaneId[s32WorkSnsId][0];
		p_stViConfig->astViInfo[s32WorkSnsId].stSnsInfo.as16LaneId[1]   =
			p_stIniCfg->as16LaneId[s32WorkSnsId][1];
		p_stViConfig->astViInfo[s32WorkSnsId].stSnsInfo.as16LaneId[2]   =
			p_stIniCfg->as16LaneId[s32WorkSnsId][2];
		p_stViConfig->astViInfo[s32WorkSnsId].stSnsInfo.as16LaneId[3]   =
			p_stIniCfg->as16LaneId[s32WorkSnsId][3];
		p_stViConfig->astViInfo[s32WorkSnsId].stSnsInfo.as16LaneId[4]   =
			p_stIniCfg->as16LaneId[s32WorkSnsId][4];

		p_stViConfig->astViInfo[s32WorkSnsId].stSnsInfo.as8PNSwap[0] =
			p_stIniCfg->as8PNSwap[s32WorkSnsId][0];
		p_stViConfig->astViInfo[s32WorkSnsId].stSnsInfo.as8PNSwap[1] =
			p_stIniCfg->as8PNSwap[s32WorkSnsId][1];
		p_stViConfig->astViInfo[s32WorkSnsId].stSnsInfo.as8PNSwap[2] =
			p_stIniCfg->as8PNSwap[s32WorkSnsId][2];
		p_stViConfig->astViInfo[s32WorkSnsId].stSnsInfo.as8PNSwap[3] =
			p_stIniCfg->as8PNSwap[s32WorkSnsId][3];
		p_stViConfig->astViInfo[s32WorkSnsId].stSnsInfo.as8PNSwap[4] =
			p_stIniCfg->as8PNSwap[s32WorkSnsId][4];
		p_stViConfig->astViInfo[s32WorkSnsId].stDevInfo.enWDRMode =
			p_stIniCfg->enWDRMode[s32WorkSnsId];
	}
}

static CVI_S32 sensor_dump_yuv(void)
{
	CVI_S32 loop = 0;
	CVI_U32 ok = 0, ng = 0;
	CVI_U8  chn = 0;
	int tmp;
	struct timespec start, end;

	CVI_TRACE_LOG(CVI_DBG_WARN, "Get frm from which chn(0~1): ");
	scanf("%d", &tmp);
	chn = tmp;
	CVI_TRACE_LOG(CVI_DBG_WARN, "how many loops to do(11111 is infinite: ");
	scanf("%d", &loop);
	while (loop > 0) {
		clock_gettime(CLOCK_MONOTONIC, &start);
		if (_vi_get_chn_frame(chn) == CVI_SUCCESS) {
			++ok;
			clock_gettime(CLOCK_MONOTONIC, &end);
			CVI_TRACE_LOG(CVI_DBG_WARN, "ms consumed: %f\n",
						(CVI_FLOAT)diff_in_us(start, end)/1000);
		} else
			++ng;
		//sleep(1);
		if (loop != 11111)
			loop--;
	}
	CVI_TRACE_LOG(CVI_DBG_WARN, "VI GetChnFrame OK(%d) NG(%d)\n", ok, ng);

	CVI_TRACE_LOG(CVI_DBG_WARN, "Dump VI yuv TEST-PASS\n");

	return CVI_SUCCESS;
}

static CVI_S32 sensor_flip_mirror(void)
{
	int flip;
	int mirror;
	int chnID;
	int pipeID;

	CVI_TRACE_LOG(CVI_DBG_WARN, "chn(0~1): ");
	scanf("%d", &chnID);
	CVI_TRACE_LOG(CVI_DBG_WARN, "Flip enable/disable(1/0): ");
	scanf("%d", &flip);
	CVI_TRACE_LOG(CVI_DBG_WARN, "Mirror enable/disable(1/0): ");
	scanf("%d", &mirror);
	pipeID = chnID;
	CVI_VI_SetChnFlipMirror(pipeID, chnID, flip, mirror);

	return CVI_SUCCESS;
}

static CVI_S32 sensor_dump_raw(void)
{
	VIDEO_FRAME_INFO_S stVideoFrame[2];
	VI_DUMP_ATTR_S attr;
	struct timeval tv1;
	int frm_num = 1, j = 0;
	CVI_U32 dev = 0, loop = 0;
	struct timespec start, end;
	CVI_S32 s32Ret = CVI_SUCCESS;

	memset(stVideoFrame, 0, sizeof(stVideoFrame));

	stVideoFrame[0].stVFrame.enPixelFormat = PIXEL_FORMAT_RGB_BAYER_12BPP;
	stVideoFrame[1].stVFrame.enPixelFormat = PIXEL_FORMAT_RGB_BAYER_12BPP;

	CVI_TRACE_LOG(CVI_DBG_WARN, "To get raw dump from dev(0~1): ");
	scanf("%d", &dev);

	attr.bEnable = 1;
	attr.u32Depth = 0;
	attr.enDumpType = VI_DUMP_TYPE_RAW;

	CVI_VI_SetPipeDumpAttr(dev, &attr);

	attr.bEnable = 0;
	attr.enDumpType = VI_DUMP_TYPE_IR;

	CVI_VI_GetPipeDumpAttr(dev, &attr);

	CVI_TRACE_LOG(CVI_DBG_WARN, "Enable(%d), DumpType(%d):\n", attr.bEnable, attr.enDumpType);
	CVI_TRACE_LOG(CVI_DBG_WARN, "how many loops to do (1~60)");
	scanf("%d", &loop);

	if (loop > 60)
		return s32Ret;

	while (loop > 0) {
		clock_gettime(CLOCK_MONOTONIC, &start);
		frm_num = 1;

		CVI_VI_GetPipeFrame(dev, stVideoFrame, 1000);

		if (stVideoFrame[1].stVFrame.u64PhyAddr[0] != 0)
			frm_num = 2;

		gettimeofday(&tv1, NULL);

		for (j = 0; j < frm_num; j++) {
			size_t image_size = stVideoFrame[j].stVFrame.u32Length[0];
			unsigned char *ptr = calloc(1, image_size);
			FILE *output;
			char img_name[128] = {0,}, order_id[8] = {0,};

			if (attr.enDumpType == VI_DUMP_TYPE_RAW) {
				stVideoFrame[j].stVFrame.pu8VirAddr[0]
					= CVI_SYS_Mmap(stVideoFrame[j].stVFrame.u64PhyAddr[0]
					  , stVideoFrame[j].stVFrame.u32Length[0]);
				CVI_TRACE_LOG(CVI_DBG_WARN, "paddr(%#"PRIx64") vaddr(%p)\n",
							stVideoFrame[j].stVFrame.u64PhyAddr[0],
							stVideoFrame[j].stVFrame.pu8VirAddr[0]);

				memcpy(ptr, (const void *)stVideoFrame[j].stVFrame.pu8VirAddr[0],
					stVideoFrame[j].stVFrame.u32Length[0]);
				CVI_SYS_Munmap((void *)stVideoFrame[j].stVFrame.pu8VirAddr[0],
						stVideoFrame[j].stVFrame.u32Length[0]);

				switch (stVideoFrame[j].stVFrame.enBayerFormat) {
				default:
				case BAYER_FORMAT_BG:
					snprintf(order_id, sizeof(order_id), "BG");
					break;
				case BAYER_FORMAT_GB:
					snprintf(order_id, sizeof(order_id), "GB");
					break;
				case BAYER_FORMAT_GR:
					snprintf(order_id, sizeof(order_id), "GR");
					break;
				case BAYER_FORMAT_RG:
					snprintf(order_id, sizeof(order_id), "RG");
					break;
				}

				snprintf(img_name, sizeof(img_name),
						"./vi_%d_%s_%s_w_%d_h_%d_x_%d_y_%d_tv_%ld_%ld.raw",
						dev, (j == 0) ? "LE" : "SE", order_id,
						stVideoFrame[j].stVFrame.u32Width,
						stVideoFrame[j].stVFrame.u32Height,
						stVideoFrame[j].stVFrame.s16OffsetLeft,
						stVideoFrame[j].stVFrame.s16OffsetTop,
						tv1.tv_sec, tv1.tv_usec);

				CVI_TRACE_LOG(CVI_DBG_WARN, "dump image %s\n", img_name);

				output = fopen(img_name, "wb");

				fwrite(ptr, image_size, 1, output);
				fclose(output);
				free(ptr);
			}
		}

		CVI_VI_ReleasePipeFrame(dev, stVideoFrame);

		clock_gettime(CLOCK_MONOTONIC, &end);
		CVI_TRACE_LOG(CVI_DBG_WARN, "ms consumed: %f\n",
					(CVI_FLOAT)diff_in_us(start, end) / 1000);

		loop--;
	}

	CVI_TRACE_LOG(CVI_DBG_WARN, "Dump VI raw TEST-PASS\n");

	return s32Ret;
}

static CVI_S32 sensor_linear_wdr_switch(void)
{
	int tmp;
	CVI_U8 wdrMode = 0;
	CVI_S32 s32Ret = CVI_SUCCESS;

	SAMPLE_COMM_VI_DestroyIsp(&g_stViConfig);
	// Stop VI.
	SAMPLE_COMM_VI_DestroyVi(&g_stViConfig);
	// Close ISP device.
	s32Ret = SAMPLE_COMM_VI_CLOSE();
	if (s32Ret != CVI_SUCCESS) {
		CVI_TRACE_LOG(CVI_DBG_ERR, "vi close failed. s32Ret: 0x%x !\n", s32Ret);
		return s32Ret;
	}
	// select which mode want to switch.
	printf("Please select sensor input mode (0:linear/1:wdr) :");
	scanf("%d", &tmp);
	wdrMode = tmp;
	if (wdrMode == 0) {
		// Reset main sensor initial config to linear setting.
		g_stIniCfg.enSnsType[0] = SONY_IMX327_2L_MIPI_2M_30FPS_12BIT;
		g_stIniCfg.enWDRMode[0] = WDR_MODE_NONE;
		// Reset slave sensor initial config to linear setting.
		g_stIniCfg.enSnsType[1] = SONY_IMX327_SLAVE_MIPI_2M_30FPS_12BIT;
		g_stIniCfg.enWDRMode[1] = WDR_MODE_NONE;
	} else {
		// Reset main sensor initial config to wdr setting.
		g_stIniCfg.enSnsType[0] = SONY_IMX327_2L_MIPI_2M_30FPS_12BIT_WDR2TO1;
		g_stIniCfg.enWDRMode[0] = WDR_MODE_2To1_LINE;
		// Reset slave sensor initial config to wdr setting.
		g_stIniCfg.enSnsType[1] = SONY_IMX327_SLAVE_MIPI_2M_30FPS_12BIT_WDR2TO1;
		g_stIniCfg.enWDRMode[1] = WDR_MODE_2To1_LINE;
	}
	// Reconfig VI setting for different mode Re-initial correctly.
	ViConfigReInit(&g_stViConfig, &g_stIniCfg);
	// open Isp device.
	s32Ret = SAMPLE_COMM_VI_OPEN();
	if (s32Ret != CVI_SUCCESS) {
		CVI_TRACE_LOG(CVI_DBG_ERR, "vi open failed. s32Ret: 0x%x !\n", s32Ret);
		return s32Ret;
	}
	// Initial VI & ISP.
	s32Ret = SAMPLE_PLAT_VI_INIT(&g_stViConfig);
	if (s32Ret != CVI_SUCCESS) {
		CVI_TRACE_LOG(CVI_DBG_ERR, "vi init failed. s32Ret: 0x%x !\n", s32Ret);
		return s32Ret;
	}

	return s32Ret;
}

int sensor_dump(void)
{
	CVI_U64 addr = 0;
	CVI_U32 size = 0;
	FILE *output;
	char img_name[128] = {0, };

	CVI_TRACE_LOG(CVI_DBG_WARN, "dump addr:\n");
	scanf("%lx", &addr);
	CVI_TRACE_LOG(CVI_DBG_WARN, "dump size(0\1):\n");
	scanf("%x", &size);

	snprintf(img_name, sizeof(img_name), "register_%lx.bin", addr);

	output = fopen(img_name, "wb");
	if (output == NULL) {
		memset(img_name, 0x0, sizeof(img_name));
		snprintf(img_name, sizeof(img_name), "register_%lx.bin", addr);
		output = fopen(img_name, "wb");
		if (output == NULL) {
			CVI_TRACE_LOG(CVI_DBG_ERR, "fopen fail\n");
			return CVI_FAILURE;
		}
	}

	void *vir_addr = CVI_SYS_Mmap(addr, size);

	fwrite(vir_addr, size, 1, output);
	fflush(output);

	CVI_SYS_Munmap(vir_addr, size);

	fclose(output);

	return CVI_SUCCESS;
}

int sensor_proc(void)
{
	CVI_S32 s32Ret = CVI_SUCCESS;
	CVI_S32 op;

	SAMPLE_PRT("---debug_info------------------------------------------------\n");
	SAMPLE_PRT("1: /proc/cvitek/vi_dbg\n");
	SAMPLE_PRT("2: /proc/cvitek/vi\n");
	SAMPLE_PRT("3: /proc/mipi-rx\n");
	scanf("%d", &op);

	switch (op) {
	case 1:
		system("cat /proc/cvitek/vi_dbg");
		break;
	case 2:
		system("cat /proc/cvitek/vi");
		break;
	case 3:
		system("cat /proc/mipi-rx");
		break;
	default:
		break;
	}

	return s32Ret;
}

//#define ENABLE_ISP_TOOL_DAEMON 1
//#define JSONRPC_PORT	(5566)
//extern void isp_daemon2_init(unsigned int port);
//extern void isp_daemon2_uninit(void);

int main(int argc, char **argv)
{
	CVI_S32 s32Ret = CVI_SUCCESS;
	CVI_S32 op;

	if (argc > 1) {
		if (argc == 3 && strcmp(argv[1], "--gc2093-service") == 0) {
			int result;

			fflush(stdout);
			gc2093_service_fd = dup(STDOUT_FILENO);
			if (gc2093_service_fd < 0 || dup2(STDERR_FILENO, STDOUT_FILENO) < 0) {
				perror("Redirecting camera service output");
				if (gc2093_service_fd >= 0)
					close(gc2093_service_fd);
				return EXIT_FAILURE;
			}
			signal(SIGPIPE, SIG_IGN);
			gc2093_service_mode = true;
			gc2093_video_seconds = UINT32_MAX;
			gc2093_isp_profile = "control";
			result = gc2093_photo(argv[2], "-");
			if (gc2093_service_fd >= 0)
				close(gc2093_service_fd);
			return result;
		}
		if (strcmp(argv[1], "--gc2093-control") == 0) {
			if (geteuid() != 0) {
				fprintf(stderr, "Run ISP control as root on the recording board.\n");
				return EXIT_FAILURE;
			}
			return gc2093_control_client(argc - 2, argv + 2);
		}
		if (argc == 4 && strcmp(argv[1], "--gc2093-photo") == 0)
			return gc2093_photo(argv[2], argv[3]);
		if (argc == 4 && strcmp(argv[1], "--gc2093-raw") == 0) {
			gc2093_raw_mode = true;
			return gc2093_photo(argv[2], argv[3]);
		}
		if ((argc == 5 || argc == 6) && strcmp(argv[1], "--gc2093-video") == 0) {
			char *end;
			unsigned long seconds;

			errno = 0;
			seconds = strtoul(argv[4], &end, 10);
			if (errno || end == argv[4] || *end || seconds < 1 || seconds > 3600) {
				fprintf(stderr, "Recording duration must be 1..3600 seconds.\n");
				return EXIT_FAILURE;
			}
			gc2093_video_seconds = (unsigned int)seconds;
			if (argc == 6) {
				if (strcmp(argv[5], "diagnostic") != 0 &&
					strcmp(argv[5], "no-sharpen") != 0 && strcmp(argv[5], "low-gain") != 0 &&
					strcmp(argv[5], "control") != 0) {
					fprintf(stderr, "Unknown ISP profile: %s.\n", argv[5]);
					return EXIT_FAILURE;
				}
				gc2093_isp_debug = true;
				gc2093_isp_profile = argv[5];
			}
			return gc2093_photo(argv[2], argv[3]);
		}
		fprintf(stderr, "Usage: %s --gc2093-photo CONFIG.ini OUTPUT.ppm\n"
			"       %s --gc2093-raw CONFIG.ini OUTPUT.raw\n"
			"       %s --gc2093-video CONFIG.ini OUTPUT.h264 SECONDS [diagnostic|no-sharpen|low-gain|control]\n"
			"       %s --gc2093-service CONFIG.ini\n"
			"       %s --gc2093-control " GC2093_CONTROL_HELP "\n",
			argv[0], argv[0], argv[0], argv[0], argv[0]);
		return EXIT_FAILURE;
	}

	s32Ret = sys_vi_init();
	if (s32Ret != CVI_SUCCESS)
		return s32Ret;

#ifdef ENABLE_ISP_TOOL_DAEMON
	isp_daemon2_init(JSONRPC_PORT);
#endif

	usleep(500 * 1000);

	system("stty erase ^H");

	do {
		SAMPLE_PRT("---Basic------------------------------------------------\n");
		SAMPLE_PRT("1: dump vi raw frame\n");
		SAMPLE_PRT("2: dump vi yuv frame\n");
		SAMPLE_PRT("3: set chn flip/mirror\n");
		SAMPLE_PRT("4: linear wdr switch\n");
		SAMPLE_PRT("5: AE debug\n");
		SAMPLE_PRT("6: sensor dump\n");
		SAMPLE_PRT("7: sensor proc\n");
		SAMPLE_PRT("255: exit\n");
		scanf("%d", &op);

		switch (op) {
		case 1:
			s32Ret = sensor_dump_raw();
			break;
		case 2:
			s32Ret = sensor_dump_yuv();
			break;
		case 3:
			s32Ret = sensor_flip_mirror();
			break;
		case 4:
			s32Ret = sensor_linear_wdr_switch();
			break;
		case 5:
			s32Ret = sensor_ae_test();
			break;
		case 6:
			s32Ret = sensor_dump();
			break;
		case 7:
			s32Ret = sensor_proc();
			break;
		default:
			break;
		}
		if (s32Ret != CVI_SUCCESS) {
			CVI_TRACE_LOG(CVI_DBG_ERR, "op(%d) failed with %#x!\n", op, s32Ret);
			break;
		}
	} while (op != 255);

#ifdef ENABLE_ISP_TOOL_DAEMON
	isp_daemon2_uninit();
#endif

	sys_vi_deinit();

	return s32Ret;
}

