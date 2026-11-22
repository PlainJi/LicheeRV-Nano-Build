#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
#include <unistd.h>
#include <getopt.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <sys/stat.h>
#include <sys/ioctl.h>
#include <sys/file.h>
#include <inttypes.h>
#include <signal.h>

#include "sample_comm.h"
#include "mipi_tx.h"
#include "sample_dsi_panel.h"

#define PANLE_ADAPTIVITY 0
static int fd;
#ifdef ARCH_SG200X
static const char *auo620_test_mode;
static unsigned int auo620_test_seconds = 30;
static volatile sig_atomic_t auo620_stop;
#endif

#define MAX_DSI_OPTIONS	128
#define LANE_MAX_NUM   5

typedef enum _ARG_TYPE_ {
	ARG_INT = 0,
	ARG_UINT,
	ARG_STRING,
} ARG_TYPE;

typedef struct _optionExt_ {
	struct option opt;
	int type;
	int64_t min;
	int64_t max;
	const char *help;
} optionExt;

typedef enum
{
	DSI_PANEL_ZCT2133V1,
	DSI_PANEL_3AML069LP01G,
	DSI_PANEL_GM8775C,
	DSI_PANEL_HX8394_EVB,
	DSI_PANEL_HX8399_1080P,
	DSI_PANEL_ICN9707,
	DSI_PANEL_ILI9881C,
	DSI_PANEL_ILI9881D,
	DSI_PANEL_JD9366AB,
	DSI_PANEL_ST7701_D300FPC9307A,
	DSI_PANEL_LT9611_1920x1080_60,
	DSI_PANEL_LT9611_1920x1080_30,
	DSI_PANEL_LT9611_1280x720_60,
	DSI_PANEL_ST7701_DXQ5D0019B480854,
	DSI_PANEL_LT9611_1024x768_60,
	DSI_PANEL_LT9611_1280x1024_60,
	DSI_PANEL_LT9611_1600x1200_60,
	DSI_PANEL_NT35521,
	DSI_PANEL_OTA7290B_1920,
	DSI_PANEL_OTA7290B,
	DSI_PANEL_ST7701,
	DSI_PANEL_ST7701_HD228001C31,
	DSI_PANEL_ST7701_HD228001C31_ALT0,
	DSI_PANEL_ST7789V,
	DSI_PANEL_ST7785M,
	DSI_PANEL_D240SI31,
	DSI_PANEL_AUO620_2LANE,
	DSI_PANEL_MAX
} DSI_PANEL_MODEL;

typedef union {
	CVI_S32 ival;
	CVI_U32 uval;
} SAMPLE_ARG;

typedef struct _inputPara_ {
	enum mipi_tx_lane_id    lane_id[LANE_MAX_NUM];
	bool                    lane_pn_swap[LANE_MAX_NUM];
	bool					lane_id_flag;
	bool					pn_swap_flag;
	DSI_PANEL_MODEL			panel_model;
} inputPara;

inputPara g_input_para = {
	.panel_model = DSI_PANEL_HX8394_EVB,
};
static struct panel_desc_s g_panel_desc = {
	.panel_name = "HX8394-720x1280",
	.dev_cfg = &dev_cfg_hx8394_720x1280,
	.hs_timing_cfg = &hs_timing_cfg_hx8394_720x1280,
	.dsi_init_cmds = dsi_init_cmds_hx8394_720x1280,
	.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_hx8394_720x1280)
};

static optionExt long_option_ext[] = {
	{{"laneid",    optional_argument, NULL, 'l'},   ARG_STRING,    0,   0,
		"laneid sequence by order"},
	{{"pnswap",    optional_argument, NULL, 'p'},   ARG_STRING,   0,   0,
		"pnswap sequence by order"},
	{{"panel",  optional_argument, NULL, 'm'},   ARG_STRING,   0,   0,
		"choose diaply panel model"},
#ifdef ARCH_SG200X
	{{"auo620-test", required_argument, NULL, 't'}, ARG_STRING, 0, 0,
		"experimental AUO620 test: probe, bars, red, green, blue, black, off"},
	{{"seconds", required_argument, NULL, 's'}, ARG_UINT, 1, 600,
		"AUO620 pattern duration (1..600, default 30 seconds)"},
#endif
	{{"dsi-control",     no_argument, NULL, 'd'}, ARG_STRING, 0,   0,
		"set/get dsi status or settings." },
	{{"help",      no_argument, NULL, 'h'},       ARG_STRING, 0,   0,
		"print usage."},
	{{NULL, 0, NULL, 0}, ARG_INT, 0, 0, "no param: just init the panel."}
};

static const char* s_panel_model_type_arr[] = {
	"ZCT2133V1",
	"3AML069LP01G",
	"GM8775C",
	"HX8394_EVB",
	"HX8399_1080P",
	"ICN9707",
	"ILI9881C",
	"ILI9881D",
	"JD9366AB",
	"ST7701_D300FPC9307A",
	"LT9611_1920x1080_60HZ",
	"LT9611_1920x1080_30HZ",
	"LT9611_1280x720_60HZ",
	"ST7701_DXQ5D0019B480854",
	"LT9611_1024x768_60HZ",
	"LT9611_1280x1024_60HZ",
	"LT9611_1600x1200_60HZ",
	"NT35521",
	"OTA7290B_1920",
	"OTA7290B",
	"ST7701",
	"ST7701_HD228001C31",
	"ST7701_HD228001C31_ALT0",
	"ST7789V",
	"ST7785M",
	"D240SI31",
	"AUO620_2LANE",
};

int dsi_init(int devno, const struct dsc_instr *cmds, int size)
{
	int ret;
	if(cmds == NULL)
	{
		return CVI_FAILURE;
	}

	for (int i = 0; i < size; i++) {
		const struct dsc_instr *instr = &cmds[i];
		struct cmd_info_s cmd_info = {
			.devno = devno,
			.cmd_size = instr->size,
			.data_type = instr->data_type,
			.cmd = (void *)instr->data
		};

		ret = mipi_tx_send_cmd(fd, &cmd_info);
		if (instr->delay)
			usleep(instr->delay * 1000);

		if (ret) {
			SAMPLE_PRT("dsi init failed at %d instr.\n", i);
			return ret;
		}
	}
	return ret;
}

#if 0
#if PANLE_ADAPTIVITY
static int dsi_get_panel_id(int devno, unsigned int *id)
{
	int ret = 0;
	unsigned char param[3] = {0xDA, 0xDB, 0xDC};
	unsigned char buf[4];

	for (int i = 0; i < 3; i++) {
		struct get_cmd_info_s get_cmd_info = {
			.devno = devno,
			.data_type = 0x06,
			.data_param = param[i],
			.get_data_size = 0x01,
			.get_data = buf
		};
		memset(buf, 0, sizeof(buf));

		ret = mipi_tx_recv_cmd(fd, &get_cmd_info);
		if (ret < 0) {
			SAMPLE_PRT("dsi get panel id fail.\n");
			return ret;
		}

		*id |= (buf[0] << (i * 8));
	}
	return ret;
}

static void dsi_panel_init_adaptivity(void)
{
	unsigned int panelid = 0;
	const struct combo_dev_cfg_s *dev_cfg   = NULL;
	const struct hs_settle_s *hs_timing_cfg = NULL;
	const struct dsc_instr *dsi_init_cmds   = NULL;
	int size = 0;

	//use one type panel's cfg to init
	mipi_tx_cfg(fd, (struct combo_dev_cfg_s *)&dev_cfg_hx8394_720x1280);

	dsi_get_panel_id(0, &panelid);
	printf("Panel ID: 0x%X\n", panelid);

	switch (panelid) {
	case 0xF9483: //EVB
		dev_cfg = &dev_cfg_hx8394_720x1280;
		hs_timing_cfg = &hs_timing_cfg_hx8394_720x1280;
		dsi_init_cmds = dsi_init_cmds_hx8394_720x1280;
		size = ARRAY_SIZE(dsi_init_cmds_hx8394_720x1280);
		memcpy(panel_name, "HX8394-720x1280", sizeof("HX8394-720x1280"));
	break;

	case 0xAA: //it's an example
		dev_cfg = &dev_cfg_ili9881c_720x1280;
		hs_timing_cfg = &hs_timing_cfg_ili9881c_720x1280;
		dsi_init_cmds = dsi_init_cmds_ili9881c_720x1280;
		size = ARRAY_SIZE(dsi_init_cmds_ili9881c_720x1280);
		memcpy(panel_name, "ILI9881C-720x1280", sizeof("ILI9881C-720x1280"));
	break;

	default:
	break;
	}

	if (panelid != 0xF9483)
		mipi_tx_cfg(fd, (struct combo_dev_cfg_s *)dev_cfg);
	dsi_init(0, dsi_init_cmds, size);
	mipi_tx_set_hs_settle(fd, hs_timing_cfg);
}
#else
static void dsi_panel_init(void)
{
	const struct combo_dev_cfg_s *dev_cfg   = NULL;
	const struct hs_settle_s *hs_timing_cfg = NULL;
	const struct dsc_instr *dsi_init_cmds   = NULL;
	int size = 0;

	dev_cfg = &dev_cfg_hx8394_720x1280;
	hs_timing_cfg = &hs_timing_cfg_hx8394_720x1280;
	dsi_init_cmds = dsi_init_cmds_hx8394_720x1280;
	size = ARRAY_SIZE(dsi_init_cmds_hx8394_720x1280);
	memcpy(panel_name, "HX8394-720x1280", sizeof("HX8394-720x1280"));

	mipi_tx_cfg(fd, (struct combo_dev_cfg_s *)dev_cfg);
	dsi_init(0, dsi_init_cmds, size);
	mipi_tx_set_hs_settle(fd, hs_timing_cfg);
}
#endif
#endif

void SAMPLE_DSI_Print_Control(void)
{
	printf(" 0: dcs send\n");
	printf(" 1: dcs get\n");
	printf(" 2: switch to lp\n");
	printf(" 3: switch to hs\n");
	printf(" 4: get hs settle settings\n");
	printf(" 5: set hs settle settings\n");
}

void printDsiHelp(char **argv)
{
	CVI_U32 idx;

	printf("// ------------------------------------------------\n");
	printf("%s --laneid=laneid sequence --pnswap=pnswap sequence --panel=select display panel model\n", argv[0]);
	printf("\noptional panel list by hdmi:\n");
	for(CVI_S32 i=0;i<DSI_PANEL_MAX;i++)
	{
		printf(" %s\n", s_panel_model_type_arr[i]);
	}
	printf("\nEX.\n");
	printf(" %s -h\n", argv[0]);
	printf(" %s --laneid=1,2,0,-1,-1 --pnswap=1,1,0,0,0\n", argv[0]);
	printf(" %s --panel=GM8775C default HX8394_EVB\n", argv[0]);
	printf(" %s -d\n", argv[0]);
	printf("// ------------------------------------------------\n");

	for (idx = 0; idx < sizeof(long_option_ext) / sizeof(optionExt); idx++) {
		if (long_option_ext[idx].opt.name == NULL)
			break;

		printf("--%s\n", long_option_ext[idx].opt.name);
		printf("    %s\n", long_option_ext[idx].help);
	}
}

CVI_S32 SAMPLE_MIPI_SET_LANEID(char* pLaneid)
{
	if (pLaneid ==NULL) {
		return CVI_FAILURE;
    }

	CVI_S32 lane_id[] = {0,0,0,0,0};
	CVI_S32 n = sscanf(pLaneid, "%02d,%02d,%02d,%02d,%02d", &lane_id[0], &lane_id[1],&lane_id[2],&lane_id[3],&lane_id[4]);

	if(n != sizeof(lane_id)/sizeof(CVI_S32)) {
		return CVI_FAILURE;
	}
	g_input_para.lane_id_flag = true;
	for(CVI_U32 i = 0; i < sizeof(lane_id)/sizeof(CVI_S32); i++) {
		if(lane_id[i] < -1 || lane_id[i] > 5) {
			return CVI_FAILURE;
		}
		g_input_para.lane_id[i] = lane_id[i];
	}

	return CVI_SUCCESS;
}

CVI_S32 SAMPLE_MIPI_SET_PNSWAP(char* pPnswap)
{
	if (pPnswap ==NULL) {
		return CVI_FAILURE;
    }

	CVI_U32 pnswap[] = {0,0,0,0,0};
	CVI_S32 n = sscanf(pPnswap, "%02d,%02d,%02d,%02d,%02d", &pnswap[0], &pnswap[1],&pnswap[2],&pnswap[3],&pnswap[4]);

	if(n != sizeof(pnswap)/sizeof(CVI_U32)) {
		return CVI_FAILURE;
	}
	g_input_para.pn_swap_flag = true;
	for(CVI_U32 i = 0; i < sizeof(pnswap)/sizeof(CVI_U32); i++) {
		if((pnswap[i] != 0) && (pnswap[i] != 1)) {
			return CVI_FAILURE;
		}
		g_input_para.lane_pn_swap[i] = (bool)(pnswap[i]);
	}

	return CVI_SUCCESS;
}

void SAMPLE_MIPI_SET_PANEL_DESC()
{
	switch(g_input_para.panel_model)
	{
		case DSI_PANEL_ILI9881C:
			g_panel_desc.panel_name = "ILI9881C-720x1280";
			g_panel_desc.dev_cfg = &dev_cfg_ili9881c_720x1280;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_ili9881c_720x1280;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_ili9881c_720x1280;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_ili9881c_720x1280);
			break;
		case DSI_PANEL_ILI9881D:
			g_panel_desc.panel_name = "ILI9881D-720x1280";
			g_panel_desc.dev_cfg = &dev_cfg_ili9881d_720x1280;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_ili9881d_720x1280;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_ili9881d_720x1280;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_ili9881d_720x1280);
			break;
		case DSI_PANEL_JD9366AB:
			g_panel_desc.panel_name = "JD9366AB-800x1280";
			g_panel_desc.dev_cfg = &dev_cfg_jd9366ab_800x1280;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_jd9366ab_800x1280;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_jd9366ab_800x1280;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_jd9366ab_800x1280);
			break;
		case DSI_PANEL_NT35521:
			g_panel_desc.panel_name = "NT35521-800x1280";
			g_panel_desc.dev_cfg = &dev_cfg_nt35521_800x1280;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_nt35521_800x1280;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_nt35521_800x1280;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_nt35521_800x1280);
			break;

		case DSI_PANEL_OTA7290B:
			g_panel_desc.panel_name = "OTA7290B-320x1280";
			g_panel_desc.dev_cfg = &dev_cfg_ota7290b_320x1280;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_ota7290b_320x1280;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_ota7290b_320x1280;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_ota7290b_320x1280);
			break;
		case DSI_PANEL_ST7701_D300FPC9307A:
			g_panel_desc.panel_name = "ST7701-480x854";
			g_panel_desc.dev_cfg = &dev_cfg_st7701_480x854;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_st7701_480x854;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_st7701_480x854;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_st7701_480x854);
			break;
		case DSI_PANEL_OTA7290B_1920:
			g_panel_desc.panel_name = "OTA7290B-440x1920";
			g_panel_desc.dev_cfg = &dev_cfg_ota7290b_440x1920;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_ota7290b_440x1920;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_ota7290b_440x1920;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_ota7290b_440x1920);
			break;
		case DSI_PANEL_ICN9707:
			g_panel_desc.panel_name = "ICN9707-480x1920";
			g_panel_desc.dev_cfg = &dev_cfg_icn9707_480x1920;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_icn9707_480x1920;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_icn9707_480x1920;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_icn9707_480x1920);
			break;
		case DSI_PANEL_3AML069LP01G:
			g_panel_desc.panel_name = "3AML069LP01G-600x1024";
			g_panel_desc.dev_cfg = &dev_cfg_3AML069LP01G_600x1024;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_3AML069LP01G_600x1024;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_3AML069LP01G_600x1024;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_3AML069LP01G_600x1024);
			break;
		case DSI_PANEL_ST7701:
			g_panel_desc.panel_name = "ST7701-480x800";
			g_panel_desc.dev_cfg = &dev_cfg_st7701_480x800;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_st7701_480x800;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_st7701_480x800;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_st7701_480x800);
			break;
		case DSI_PANEL_ST7701_HD228001C31:
			g_panel_desc.panel_name = "ST7701-368x552";
			g_panel_desc.dev_cfg = &dev_cfg_st7701_368x552;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_st7701_368x552;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_st7701_368x552;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_st7701_368x552);
			break;
		case DSI_PANEL_ST7701_HD228001C31_ALT0:
			g_panel_desc.panel_name = "ST7701-368x552-alt0";
			g_panel_desc.dev_cfg = &dev_cfg_st7701_368x552_alt0;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_st7701_368x552_alt0;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_st7701_368x552_alt0;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_st7701_368x552_alt0);
			break;
		case DSI_PANEL_ST7785M:
			g_panel_desc.panel_name = "ST77825M-240x320";
			g_panel_desc.dev_cfg = &dev_cfg_st7785m_240x320;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_st7785m_240x320;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_st7785m_240x320;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_st7785m_240x320);
			break;
		case DSI_PANEL_ZCT2133V1:
			g_panel_desc.panel_name = "ZCT2133V1-800x1280";
			g_panel_desc.dev_cfg = &dev_cfg_zct2133v1_800x1280;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_zct2133v1_800x1280;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_zct2133v1_800x1280;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_zct2133v1_800x1280);
			break;
		case DSI_PANEL_HX8399_1080P:
			g_panel_desc.panel_name = "HX8399_1080x1920";
			g_panel_desc.dev_cfg = &dev_cfg_hx8399_1080x1920;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_hx8399_1080x1920;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_hx8399_1080x1920;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_hx8399_1080x1920);
			break;
		case DSI_PANEL_GM8775C:
			g_panel_desc.panel_name = "GM8775C";
			g_panel_desc.dev_cfg = &dev_cfg_gm8775c;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_gm8775c;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_gm8775c;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_gm8775c);
			break;
		case DSI_PANEL_LT9611_1920x1080_60:
			g_panel_desc.panel_name = "LT9611-1920x1080_60";
			g_panel_desc.dev_cfg = &dev_cfg_lt9611_1920x1080_60Hz;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_lt9611;
			g_panel_desc.dsi_init_cmds = NULL;
			g_panel_desc.dsi_init_cmds_size = 0;
			break;
		case DSI_PANEL_LT9611_1920x1080_30:
			g_panel_desc.panel_name = "LT9611-1920x1080_30";
			g_panel_desc.dev_cfg = &dev_cfg_lt9611_1920x1080_30Hz;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_lt9611;
			g_panel_desc.dsi_init_cmds = NULL;
			g_panel_desc.dsi_init_cmds_size = 0;
			break;
		case DSI_PANEL_LT9611_1280x720_60:
			g_panel_desc.panel_name = "LT9611-1280x720_60";
			g_panel_desc.dev_cfg = &dev_cfg_lt9611_1280x720_60Hz;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_lt9611;
			g_panel_desc.dsi_init_cmds = NULL;
			g_panel_desc.dsi_init_cmds_size = 0;
			break;
		case DSI_PANEL_LT9611_1024x768_60:
			g_panel_desc.panel_name = "LT9611-1024x768_60";
			g_panel_desc.dev_cfg = &dev_cfg_lt9611_1024x768_60Hz;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_lt9611;
			g_panel_desc.dsi_init_cmds = NULL;
			g_panel_desc.dsi_init_cmds_size = 0;
			break;
		case DSI_PANEL_LT9611_1280x1024_60:
			g_panel_desc.panel_name = "LT9611-1280x1024_60";
			g_panel_desc.dev_cfg = &dev_cfg_lt9611_1280x1024_60Hz;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_lt9611;
			g_panel_desc.dsi_init_cmds = NULL;
			g_panel_desc.dsi_init_cmds_size = 0;
			break;
		case DSI_PANEL_LT9611_1600x1200_60:
			g_panel_desc.panel_name = "LT9611-1600x1200_60";
			g_panel_desc.dev_cfg = &dev_cfg_lt9611_1600x1200_60Hz;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_lt9611;
			g_panel_desc.dsi_init_cmds = NULL;
			g_panel_desc.dsi_init_cmds_size = 0;
			break;
		case DSI_PANEL_ST7701_DXQ5D0019B480854:
			g_panel_desc.panel_name = "ST7701-480x854dxq";
			g_panel_desc.dev_cfg = &dev_cfg_st7701_480x854dxq;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_st7701_480x854dxq;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_st7701_480x854dxq;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_st7701_480x854dxq);
			break;
		case DSI_PANEL_D240SI31:
			g_panel_desc.panel_name = "D240SI31";
			g_panel_desc.dev_cfg = &dev_cfg_d240si31;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_d240si31;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_d240si31;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_d240si31);
			break;
#ifdef ARCH_SG200X
		case DSI_PANEL_AUO620_2LANE:
			g_panel_desc.panel_name = "AUO620-HX8394F-720x1280-2lane-experimental";
			g_panel_desc.dev_cfg = &dev_cfg_auo620_2lane;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_auo620;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_auo620;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_auo620);
			break;
#endif
		case DSI_PANEL_HX8394_EVB:
		default:
			printf("default\n");
			g_panel_desc.panel_name = "HX8394-720x1280";
			g_panel_desc.dev_cfg = &dev_cfg_hx8394_720x1280;
			g_panel_desc.hs_timing_cfg = &hs_timing_cfg_hx8394_720x1280;
			g_panel_desc.dsi_init_cmds = dsi_init_cmds_hx8394_720x1280;
			g_panel_desc.dsi_init_cmds_size = ARRAY_SIZE(dsi_init_cmds_hx8394_720x1280);
			break;
	}
	if(g_input_para.pn_swap_flag)
	{
		for(CVI_U32 i = 0; i < LANE_MAX_NUM; i++) {
			g_panel_desc.dev_cfg->lane_pn_swap[i] = g_input_para.lane_pn_swap[i];
		}
	}
	if(g_input_para.lane_id_flag)
	{
		for(CVI_U32 i = 0; i < LANE_MAX_NUM; i++) {
			g_panel_desc.dev_cfg->lane_id[i] = g_input_para.lane_id[i];
		}
	}
}

CVI_S32 SAMPLE_MIPI_SET_PANEL_MODEL(char* pinput_str)
{
	CVI_S32 i = 0;
	bool is_find = false;
	DSI_PANEL_MODEL panel_model = DSI_PANEL_HX8394_EVB;

	for(i=0;i<DSI_PANEL_MAX;i++)
	{
		if (strcmp(pinput_str, s_panel_model_type_arr[i]) == 0)
		{
			is_find = true;
			break;
		}
	}

	if(is_find)
	{
		panel_model = (DSI_PANEL_MODEL)i;
	}
	else
	{
		return CVI_FAILURE;
	}
	g_input_para.panel_model = panel_model;
	return CVI_SUCCESS;
}

CVI_S32 SAMPLE_MIPI_TX_ENABLE()
{
	fd = open(MIPI_TX_NAME, O_RDWR | O_NONBLOCK, 0);
	if (fd == -1) {
		SAMPLE_PRT("Cannot open '%s': %d, %s\n", MIPI_TX_NAME, errno, strerror(errno));
		return CVI_FAILURE;
	}

	mipi_tx_disable(fd);
	mipi_tx_cfg(fd, (struct combo_dev_cfg_s *)g_panel_desc.dev_cfg);
	dsi_init(0, g_panel_desc.dsi_init_cmds, g_panel_desc.dsi_init_cmds_size);
	mipi_tx_set_hs_settle(fd, g_panel_desc.hs_timing_cfg);
	mipi_tx_enable(fd);

	printf("Init for MIPI-Driver-%s\n", g_panel_desc.panel_name);

	return CVI_SUCCESS;
}

#ifdef ARCH_SG200X
#include "auo620_backlight.h"
static void auo620_signal_handler(int signal_number)
{
	(void)signal_number;
	auo620_stop = 1;
}

static int auo620_backlight(int level)
{
	return auo620_set_backlight(level);
}

static int auo620_shutdown(void)
{
	CVI_U8 display_off = 0x28;
	CVI_U8 sleep_in = 0x10;
	struct cmd_info_s command = {
		.devno = 0, .data_type = 0x05, .cmd_size = 1, .cmd = &display_off
	};
	int result = auo620_backlight(0);

	if (mipi_tx_send_cmd(fd, &command) != 0)
		result = -1;
	usleep(20000);
	command.cmd = &sleep_in;
	if (mipi_tx_send_cmd(fd, &command) != 0)
		result = -1;
	usleep(50000);
	if (mipi_tx_disable(fd) != 0)
		result = -1;
	return result;
}

static int auo620_probe(void)
{
	CVI_U8 return_size[] = {3, 0};
	CVI_U8 identifier[3] = {0};
	struct cmd_info_s command = {
		.devno = 0, .data_type = 0x37, .cmd_size = 2, .cmd = return_size
	};
	struct get_cmd_info_s read_command = {
		.devno = 0, .data_type = 0x06, .data_param = 0x04,
		.get_data_size = sizeof(identifier), .get_data = identifier
	};

	if (mipi_tx_send_cmd(fd, &command) != 0 || mipi_tx_recv_cmd(fd, &read_command) != 0) {
		fprintf(stderr, "Panel ID read failed; check power, reset, D0 mapping and BTA support.\n");
		return -1;
	}
	printf("DCS 0x04 response: %02x %02x %02x\n", identifier[0], identifier[1], identifier[2]);
	if ((identifier[0] == 0 && identifier[1] == 0 && identifier[2] == 0) ||
		(identifier[0] == 0xff && identifier[1] == 0xff && identifier[2] == 0xff)) {
		fprintf(stderr, "Empty/all-ones ID is inconclusive, not a successful panel detection.\n");
		return -1;
	}
	printf("Response received; this does not verify two-lane video or the exact module model.\n");
	return 0;
}

static int auo620_test(void)
{
	enum VO_PATTERN_MODE pattern;
	unsigned int data_lanes = 0, clock_lanes = 0;
	int result = -1;
	int display_lock;
	bool layer_ready = false;

	if (strcmp(auo620_test_mode, "bars") == 0)
		pattern = VO_PAT_COLORBAR;
	else if (strcmp(auo620_test_mode, "red") == 0)
		pattern = VO_PAT_RED;
	else if (strcmp(auo620_test_mode, "green") == 0)
		pattern = VO_PAT_GREEN;
	else if (strcmp(auo620_test_mode, "blue") == 0)
		pattern = VO_PAT_BLUE;
	else if (strcmp(auo620_test_mode, "black") == 0)
		pattern = VO_PAT_BLACK;
	else if (strcmp(auo620_test_mode, "probe") == 0 || strcmp(auo620_test_mode, "off") == 0)
		pattern = VO_PAT_OFF;
	else {
		fprintf(stderr, "Unknown AUO620 test mode: %s\n", auo620_test_mode);
		return EXIT_FAILURE;
	}
	for (unsigned int lane = 0; lane < LANE_MAX_NUM; lane++) {
		int lane_id = (int)g_panel_desc.dev_cfg->lane_id[lane];
		if (lane_id == MIPI_TX_LANE_CLK)
			clock_lanes++;
		else if (lane_id == MIPI_TX_LANE_0 || lane_id == MIPI_TX_LANE_1)
			data_lanes++;
		else if (lane_id != -1) {
			fprintf(stderr, "AUO620 test requires only D0, D1 and CLK.\n");
			return EXIT_FAILURE;
		}
	}
	if (data_lanes != 2 || clock_lanes != 1) {
		fprintf(stderr, "AUO620 test requires two data lanes and one clock lane.\n");
		return EXIT_FAILURE;
	}
	display_lock = open("/run/auo620-display.lock", O_CREAT | O_RDWR, 0600);
	if (display_lock < 0 || flock(display_lock, LOCK_EX | LOCK_NB) != 0) {
		perror("AUO620 display is already owned or lock unavailable");
		if (display_lock >= 0)
			close(display_lock);
		return EXIT_FAILURE;
	}
	fd = open(MIPI_TX_NAME, O_RDWR | O_NONBLOCK);
	if (fd < 0) {
		perror(MIPI_TX_NAME);
		close(display_lock);
		return EXIT_FAILURE;
	}
	if (strcmp(auo620_test_mode, "off") == 0) {
		result = auo620_shutdown();
		goto close_device;
	}
	if (auo620_backlight(0) != 0)
		goto close_device;
	printf("EXPERIMENTAL AUO620: BA=0x71, RGB888, two lanes, pixel clock=%u kHz\n",
		g_panel_desc.dev_cfg->pixel_clk);
	for (unsigned int lane = 0; lane < LANE_MAX_NUM; lane++)
		printf("PHY%u: lane=%d pn_swap=%d\n", lane,
			(int)g_panel_desc.dev_cfg->lane_id[lane], g_panel_desc.dev_cfg->lane_pn_swap[lane]);
	if (mipi_tx_disable(fd) != 0 ||
		mipi_tx_cfg(fd, g_panel_desc.dev_cfg) != 0 ||
		mipi_tx_set_hs_settle(fd, g_panel_desc.hs_timing_cfg) != 0 ||
		auo620_backlight(0) != 0)
		goto close_device;
	if (strcmp(auo620_test_mode, "probe") == 0) {
		result = auo620_probe();
		mipi_tx_disable(fd);
		goto close_device;
	}
	if (dsi_init(0, g_panel_desc.dsi_init_cmds, g_panel_desc.dsi_init_cmds_size) != 0)
		goto shutdown_panel;
	if (CVI_SYS_Init() != CVI_SUCCESS) {
		fprintf(stderr, "CVI_SYS_Init failed; check matching SDK modules and /dev devices.\n");
		goto shutdown_panel;
	}
	signal(SIGINT, auo620_signal_handler);
	signal(SIGTERM, auo620_signal_handler);
	/* Disabling the LVGL layer leaves a black window mask over test patterns. */
	if (CVI_VO_EnableVideoLayer(0) != CVI_SUCCESS) {
		fprintf(stderr, "Cannot enable VO layer for test pattern.\n");
	} else {
		layer_ready = true;
	}
	if (!layer_ready || CVI_VO_ShowPattern(0, pattern) != CVI_SUCCESS || mipi_tx_enable(fd) != 0 ||
		auo620_backlight(1) != 0) {
		fprintf(stderr, "Cannot enable VO test pattern.\n");
	} else {
		printf("Pattern %s enabled for %u seconds; verify the screen visually.\n",
			auo620_test_mode, auo620_test_seconds);
		fflush(stdout);
		for (unsigned int elapsed = 0; elapsed < auo620_test_seconds && !auo620_stop; elapsed++)
			sleep(1);
		result = 0;
	}
	if (layer_ready) {
		if (CVI_VO_ShowPattern(0, VO_PAT_BLACK) != CVI_SUCCESS)
			result = -1;
		if (CVI_VO_DisableVideoLayer(0) != CVI_SUCCESS)
			result = -1;
	}
	if (auo620_shutdown() != 0)
		result = -1;
	CVI_SYS_Exit();
	goto close_device;
shutdown_panel:
	if (auo620_shutdown() != 0)
		result = -1;
close_device:
	close(fd);
	close(display_lock);
	return result == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
}
#endif

void SAMPLE_DSI_CONTROLE()
{
	do {
		CVI_U32 tmp;
		SAMPLE_DSI_Print_Control();
		printf(" others: exit\n");
		printf("input op: ");

		scanf("%d", &tmp);
		if (tmp == 0) {
			struct cmd_info_s cmd_info;
			CVI_U8 data[16] = { 0 };
			int len = 0;

			printf("data size: ");
			scanf("%d", &tmp);
			cmd_info.cmd_size = tmp;

			printf("data type: 0x");
			scanf("%x", &tmp);
			cmd_info.data_type = tmp;

			do {
				printf("data[%d]: 0x", len);
				scanf("%x", &tmp);
				data[len++] = tmp;
			} while (len < cmd_info.cmd_size);
			cmd_info.cmd = data;
			mipi_tx_send_cmd(fd, &cmd_info);
		} else if (tmp == 1) {
			struct get_cmd_info_s cmd_info;
			CVI_U8 data[4] = { 0 };

			printf("get data size: ");
			scanf("%d", &tmp);
			cmd_info.get_data_size = tmp;

			printf("data type: 0x");
			scanf("%x", &tmp);
			cmd_info.data_type = tmp;

			printf("data param: 0x");
			scanf("%x", &tmp);
			cmd_info.data_param = tmp;

			cmd_info.get_data = data;
			mipi_tx_recv_cmd(fd, &cmd_info);
			printf("data[0]: %#x [1]: %#x [2]: %#x [3]: %#x\n"
				, cmd_info.get_data[0], cmd_info.get_data[1]
				, cmd_info.get_data[2], cmd_info.get_data[3]);
		} else if (tmp == 2) {
			mipi_tx_disable(fd);
		} else if (tmp == 3) {
			mipi_tx_enable(fd);
		} else if (tmp == 4) {
			struct hs_settle_s hs_cfg;

			mipi_tx_get_hs_settle(fd, &hs_cfg);
			printf("prepare(%d) zero(%d) trail(%d)\n",
				hs_cfg.prepare, hs_cfg.zero, hs_cfg.trail);
		} else if (tmp == 5) {
			struct hs_settle_s hs_cfg;

			printf("prepare: ");
			scanf("%d", &tmp);
			hs_cfg.prepare = tmp;

			printf("zero: ");
			scanf("%d", &tmp);
			hs_cfg.zero = tmp;

			printf("trail: ");
			scanf("%d", &tmp);
			hs_cfg.trail = tmp;

			mipi_tx_set_hs_settle(fd, &hs_cfg);
		} else
			break;
	} while (1);
}

int main(int argc, char *argv[])
{
	if(argc == 1) {
		SAMPLE_MIPI_TX_ENABLE();
		return CVI_SUCCESS;
	}

	struct option long_options[MAX_DSI_OPTIONS + 1];
	CVI_S32 ch, idx, ret;

	memset((void *)long_options, 0, sizeof(long_options));

	for (idx = 0; idx < MAX_DSI_OPTIONS; idx++) {
		if (long_option_ext[idx].opt.name == NULL)
			break;

		if (idx >= MAX_DSI_OPTIONS) {
			CVI_TRACE_LOG(CVI_DBG_ERR, "too many options\n");
			return -1;
		}

		memcpy(&long_options[idx], &long_option_ext[idx].opt, sizeof(struct option));
	}

	optind = 0;
	while ((ch = getopt_long(argc, argv, "dh", long_options, &idx)) != -1) {
		switch (ch) {
		case 'l':
			ret = SAMPLE_MIPI_SET_LANEID(optarg);
			if(ret != CVI_SUCCESS) {
				CVI_TRACE_LOG(CVI_DBG_ERR, "invalid laneid parameter\n");
				return ret;
			}
			break;
		case 'p':
			ret = SAMPLE_MIPI_SET_PNSWAP(optarg);
			if(ret != CVI_SUCCESS) {
				CVI_TRACE_LOG(CVI_DBG_ERR, "invalid pnswap parameter\n");
				return ret;
			}
			break;
		case 'm':
			ret = SAMPLE_MIPI_SET_PANEL_MODEL(optarg);
			if(ret != CVI_SUCCESS) {
				CVI_TRACE_LOG(CVI_DBG_ERR, "invalid input panel model\n");
				return ret;
			}
			break;
#ifdef ARCH_SG200X
		case 't':
			auo620_test_mode = optarg;
			break;
		case 's': {
			char *end;
			unsigned long seconds;
			errno = 0;
			seconds = strtoul(optarg, &end, 10);
			if (errno || *end || !*optarg || seconds < 1 || seconds > 600) {
				fprintf(stderr, "--seconds must be between 1 and 600.\n");
				return EXIT_FAILURE;
			}
			auo620_test_seconds = seconds;
			break;
		}
#endif
		case 'd':
			if(argc > 2) {
				CVI_TRACE_LOG(CVI_DBG_ERR, "usage:%s -d. -d can't use in the same time with other command\n", argv[0]);
				return CVI_FAILURE;
			}
			SAMPLE_DSI_CONTROLE();
			break;
		case 'h':
			printDsiHelp(argv);
			return CVI_SUCCESS;
		default:
			SAMPLE_PRT("ch = %c\n", ch);
			printDsiHelp(argv);
			return EXIT_FAILURE;
		}
	}

	if(optind < argc){
		printDsiHelp(argv);
		return EXIT_FAILURE;
	}

#ifdef ARCH_SG200X
	if (auo620_test_mode)
		g_input_para.panel_model = DSI_PANEL_AUO620_2LANE;
#endif
	SAMPLE_MIPI_SET_PANEL_DESC();
#ifdef ARCH_SG200X
	if (auo620_test_mode)
		return auo620_test();
#endif
	SAMPLE_MIPI_TX_ENABLE();
	return CVI_SUCCESS;
}
