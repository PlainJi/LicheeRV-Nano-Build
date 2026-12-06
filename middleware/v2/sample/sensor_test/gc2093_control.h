#ifndef GC2093_CONTROL_H
#define GC2093_CONTROL_H

static unsigned long camera_again_max = 74976, camera_dgain_max = 10240;
static unsigned int camera_output_fps = 30;

static void camera_control_profile(int os04a10)
{
	camera_again_max = os04a10 ? 68200 : 74976;
	camera_dgain_max = os04a10 ? 16373 : 10240;
	/* Stock OS04A10 timing on the Sipeed oscillator-equipped module is 24 fps. */
	camera_output_fps = os04a10 ? 24 : 30;
}

#ifndef GC2093_CONTROL_PATH
#define GC2093_CONTROL_PATH "/run/gc2093-control.sock"
#endif

#define GC2093_CONTROL_HELP \
	"status | manual US AGAIN DGAIN ISPDGAIN | auto | " \
	"sharpen 0..255 | presharpen 0..255 | ynr 0..255 | reset"

static int gc2093_control_stop(int fd)
{
	int result = 0;

	if (close(fd) != 0) {
		perror("Closing ISP control socket");
		result = -1;
	}
	if (unlink(GC2093_CONTROL_PATH) != 0) {
		perror("Removing ISP control socket");
		result = -1;
	}
	return result;
}

static int gc2093_control_start(void)
{
	struct sockaddr_un address = {.sun_family = AF_UNIX, .sun_path = GC2093_CONTROL_PATH};
	mode_t previous_mask;
	int fd, result;

	if (gc2093_sdk_check(CVI_ISP_GetExposureAttr(0, &gc2093_original_exposure),
		"ISP control snapshot exposure") != CVI_SUCCESS ||
		gc2093_sdk_check(CVI_ISP_GetSharpenAttr(0, &gc2093_original_sharpen),
		"ISP control snapshot sharpen") != CVI_SUCCESS ||
		gc2093_sdk_check(CVI_ISP_GetPreSharpenAttr(0, &gc2093_original_presharpen),
		"ISP control snapshot presharpen") != CVI_SUCCESS ||
		gc2093_sdk_check(CVI_ISP_GetYNRAttr(0, &gc2093_original_ynr),
		"ISP control snapshot YNR") != CVI_SUCCESS)
		return -1;
	fd = socket(AF_UNIX, SOCK_DGRAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
	if (fd < 0) {
		perror("Creating ISP control socket");
		return -1;
	}
	previous_mask = umask(0077);
	result = bind(fd, (struct sockaddr *)&address, sizeof(address));
	umask(previous_mask);
	if (result != 0) {
		perror("Binding ISP control socket (another recorder or stale socket?)");
		close(fd);
		return -1;
	}
	gc2093_exposure_changed = gc2093_sharpen_changed = gc2093_ynr_changed = true;
	printf("Live ISP control ready: %s (root only). Gains use 1024 = 1x.\n", GC2093_CONTROL_PATH);
	fflush(stdout);
	return fd;
}

static int gc2093_control_status(char *reply, size_t size)
{
	ISP_EXP_INFO_S info;
	ISP_EXPOSURE_ATTR_S exposure;
	ISP_SHARPEN_ATTR_S sharpen;
	ISP_PRESHARPEN_ATTR_S presharpen;
	ISP_YNR_ATTR_S ynr;

	if (gc2093_sdk_check(CVI_ISP_QueryExposureInfo(0, &info), "ISP control exposure info") != CVI_SUCCESS ||
		gc2093_sdk_check(CVI_ISP_GetExposureAttr(0, &exposure), "ISP control get exposure") != CVI_SUCCESS ||
		gc2093_sdk_check(CVI_ISP_GetSharpenAttr(0, &sharpen), "ISP control get sharpen") != CVI_SUCCESS ||
		gc2093_sdk_check(CVI_ISP_GetPreSharpenAttr(0, &presharpen), "ISP control get presharpen") != CVI_SUCCESS ||
		gc2093_sdk_check(CVI_ISP_GetYNRAttr(0, &ynr), "ISP control get YNR") != CVI_SUCCESS)
		return -1;
	snprintf(reply, size,
		"OK mode=%s actual: exposure_us=%u again=%u dgain=%u isp_gain=%u ISO=%u luma=%u fps_raw=%u\n"
		"requested_manual: exposure_us=%u again=%u dgain=%u isp_gain=%u (1024=1x)\n"
		"sharpen: enabled=%d mode=%d gain=%u auto_endpoints=%u..%u\n"
		"presharpen: enabled=%d mode=%d gain=%u auto_endpoints=%u..%u\n"
		"ynr: enabled=%d mode=%d strength=%u auto_endpoints=%u..%u",
		exposure.enOpType == OP_TYPE_AUTO ? "auto" : "manual",
		info.u32ExpTime, info.u32AGain, info.u32DGain, info.u32ISPDGain,
		info.u32ISO, info.u8AveLum, info.u32Fps,
		exposure.stManual.u32ExpTime, exposure.stManual.u32AGain,
		exposure.stManual.u32DGain, exposure.stManual.u32ISPDGain,
		sharpen.Enable, sharpen.enOpType, sharpen.stManual.GlobalGain,
		sharpen.stAuto.GlobalGain[0], sharpen.stAuto.GlobalGain[ISP_AUTO_ISO_STRENGTH_NUM - 1],
		presharpen.Enable, presharpen.enOpType, presharpen.stManual.GlobalGain,
		presharpen.stAuto.GlobalGain[0], presharpen.stAuto.GlobalGain[ISP_AUTO_ISO_STRENGTH_NUM - 1],
		ynr.Enable, ynr.enOpType, ynr.stManual.NoiseSuppressStr,
		ynr.stAuto.NoiseSuppressStr[0], ynr.stAuto.NoiseSuppressStr[ISP_AUTO_ISO_STRENGTH_NUM - 1]);
	return 0;
}

static int gc2093_control_number(const char *text, unsigned long minimum,
	unsigned long maximum, unsigned long *value)
{
	char *end;

	if (!text[0] || strspn(text, "0123456789") != strlen(text))
		return -1;
	errno = 0;
	*value = strtoul(text, &end, 10);
	return errno || *end || *value < minimum || *value > maximum ? -1 : 0;
}

/* A rejected SDK update may already have changed state: roll it back explicitly. */
#define GC2093_CONTROL_SET(setter, next, old) do { \
	if (gc2093_sdk_check(setter(0, &(next)), #setter) != CVI_SUCCESS) { \
		snprintf(reply, size, "ERR %s failed; previous settings restored", #setter); \
		if (gc2093_sdk_check(setter(0, &(old)), #setter " rollback") != CVI_SUCCESS) { \
			snprintf(reply, size, "ERR %s and rollback failed; stopping recording", #setter); \
			return -1; \
		} \
		return 0; \
	} \
} while (0)

static int gc2093_control_command(char *command, char *reply, size_t size)
{
	char *args[6], *save = NULL, *token;
	unsigned long values[4] = {0};
	unsigned int count = 0, index;

	for (token = strtok_r(command, " \t\r\n", &save); token;
		token = strtok_r(NULL, " \t\r\n", &save)) {
		if (count == 6)
			goto invalid;
		args[count++] = token;
	}
	if (!count)
		goto invalid;
	if (count == 1 && strcmp(args[0], "status") == 0) {
		if (gc2093_control_status(reply, size) != 0)
			snprintf(reply, size, "ERR ISP status query failed");
		return 0;
	}
	if ((count == 5 && strcmp(args[0], "manual") == 0) ||
		(count == 1 && strcmp(args[0], "auto") == 0)) {
		ISP_EXPOSURE_ATTR_S old, next;

		if (count == 5 &&
			(gc2093_control_number(args[1], 10, 33000, &values[0]) ||
			gc2093_control_number(args[2], 1024, camera_again_max, &values[1]) ||
			gc2093_control_number(args[3], 1024, camera_dgain_max, &values[2]) ||
			gc2093_control_number(args[4], 1024, 32767, &values[3]))) {
			snprintf(reply, size, "ERR ranges: US=10..33000 AGAIN=1024..%lu "
				"DGAIN=1024..%lu ISPDGAIN=1024..32767; gains use 1024=1x",
				camera_again_max, camera_dgain_max);
			return 0;
		}
		if (gc2093_sdk_check(CVI_ISP_GetExposureAttr(0, &old), "ISP control get exposure") != CVI_SUCCESS)
			goto sdk_error;
		next = old;
		next.bByPass = CVI_FALSE;
		next.stAuto.enAEMode = AE_MODE_FIX_FRAME_RATE;
		next.stAuto.stExpTimeRange.u32Max = 33000;
		if (next.stAuto.stExpTimeRange.u32Min > 33000)
			next.stAuto.stExpTimeRange.u32Min = 33000;
		next.enOpType = count == 5 ? OP_TYPE_MANUAL : OP_TYPE_AUTO;
		if (count == 5) {
			next.stManual.enGainType = AE_TYPE_GAIN;
			next.stManual.enExpTimeOpType = OP_TYPE_MANUAL;
			next.stManual.enAGainOpType = OP_TYPE_MANUAL;
			next.stManual.enDGainOpType = OP_TYPE_MANUAL;
			next.stManual.enISPDGainOpType = OP_TYPE_MANUAL;
			next.stManual.u32ExpTime = values[0];
			next.stManual.u32AGain = values[1];
			next.stManual.u32DGain = values[2];
			next.stManual.u32ISPDGain = values[3];
		}
		GC2093_CONTROL_SET(CVI_ISP_SetExposureAttr, next, old);
	} else if (count == 2 && (strcmp(args[0], "sharpen") == 0 ||
		strcmp(args[0], "presharpen") == 0 || strcmp(args[0], "ynr") == 0)) {
		if (gc2093_control_number(args[1], 0, 255, &values[0]))
			goto invalid;
		if (strcmp(args[0], "sharpen") == 0) {
			ISP_SHARPEN_ATTR_S old, next;

			if (gc2093_sdk_check(CVI_ISP_GetSharpenAttr(0, &old), "ISP control get sharpen") != CVI_SUCCESS)
				goto sdk_error;
			next = old;
			next.Enable = values[0] != 0;
			next.stManual.GlobalGain = values[0];
			for (index = 0; index < ISP_AUTO_ISO_STRENGTH_NUM; index++)
				next.stAuto.GlobalGain[index] = values[0];
			GC2093_CONTROL_SET(CVI_ISP_SetSharpenAttr, next, old);
		} else if (strcmp(args[0], "presharpen") == 0) {
			ISP_PRESHARPEN_ATTR_S old, next;

			if (gc2093_sdk_check(CVI_ISP_GetPreSharpenAttr(0, &old), "ISP control get presharpen") != CVI_SUCCESS)
				goto sdk_error;
			next = old;
			next.Enable = values[0] != 0;
			next.stManual.GlobalGain = values[0];
			for (index = 0; index < ISP_AUTO_ISO_STRENGTH_NUM; index++)
				next.stAuto.GlobalGain[index] = values[0];
			GC2093_CONTROL_SET(CVI_ISP_SetPreSharpenAttr, next, old);
		} else {
			ISP_YNR_ATTR_S old, next;

			if (gc2093_sdk_check(CVI_ISP_GetYNRAttr(0, &old), "ISP control get YNR") != CVI_SUCCESS)
				goto sdk_error;
			next = old;
			next.Enable = CVI_TRUE;
			next.stManual.NoiseSuppressStr = values[0];
			for (index = 0; index < ISP_AUTO_ISO_STRENGTH_NUM; index++)
				next.stAuto.NoiseSuppressStr[index] = values[0];
			GC2093_CONTROL_SET(CVI_ISP_SetYNRAttr, next, old);
		}
	} else if (count == 1 && strcmp(args[0], "reset") == 0) {
		/* Keep the snapshot valid for further commands and final teardown. */
		int result = gc2093_isp_profile_restore();

		gc2093_exposure_changed = gc2093_sharpen_changed = gc2093_ynr_changed = true;
		if (result != 0) {
			snprintf(reply, size, "ERR restoring ISP snapshot failed; stopping recording");
			return -1;
		}
	} else {
		goto invalid;
	}
	snprintf(reply, size, "OK accepted %s; allow several frames to settle, then query status", args[0]);
	return 0;
sdk_error:
	snprintf(reply, size, "ERR reading ISP settings failed; command not applied");
	return 0;
invalid:
	snprintf(reply, size, "ERR usage: " GC2093_CONTROL_HELP);
	return 0;
}

#undef GC2093_CONTROL_SET

static int gc2093_control_poll(int fd)
{
	struct sockaddr_un peer;
	socklen_t length = sizeof(peer);
	char command[256], reply[1024];
	ssize_t received;
	int result = 0;

	received = recvfrom(fd, command, sizeof(command) - 1, MSG_TRUNC,
		(struct sockaddr *)&peer, &length);
	if (received < 0) {
		if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)
			return 0;
		perror("Reading ISP control command");
		return -1;
	}
	if ((size_t)received >= sizeof(command) || memchr(command, '\0', received)) {
		snprintf(reply, sizeof(reply), "ERR oversized command or embedded NUL");
	} else {
		command[received] = '\0';
		result = gc2093_control_command(command, reply, sizeof(reply));
	}
	printf("ISP control: %s\n", reply);
	fflush(stdout);
	if (sendto(fd, reply, strlen(reply), MSG_DONTWAIT,
		(struct sockaddr *)&peer, length) < 0)
		perror("Replying to ISP control client");
	return result;
}

static int gc2093_control_client(int argc, char **argv)
{
	struct sockaddr_un server = {.sun_family = AF_UNIX, .sun_path = GC2093_CONTROL_PATH};
	struct sockaddr_un local = {.sun_family = AF_UNIX};
	struct timeval timeout = {.tv_sec = 2};
	char command[256] = {0}, reply[1024];
	size_t used = 0;
	ssize_t received;
	int fd, index, result = EXIT_FAILURE;

	if (argc < 1 || argc > 5) {
		fprintf(stderr, "Usage: --gc2093-control " GC2093_CONTROL_HELP "\n");
		return EXIT_FAILURE;
	}
	for (index = 0; index < argc; index++) {
		size_t length = strlen(argv[index]);

		if (!length || length + 1 >= sizeof(command) - used) {
			fprintf(stderr, "ISP control argument is empty or too long.\n");
			return EXIT_FAILURE;
		}
		if (index)
			command[used++] = ' ';
		memcpy(command + used, argv[index], length);
		used += length;
	}
	fd = socket(AF_UNIX, SOCK_DGRAM | SOCK_CLOEXEC, 0);
	if (fd < 0) {
		perror("Creating ISP control client");
		return EXIT_FAILURE;
	}
	snprintf(local.sun_path + 1, sizeof(local.sun_path) - 1, "gc2093-ctl-%ld", (long)getpid());
	if (bind(fd, (struct sockaddr *)&local,
		offsetof(struct sockaddr_un, sun_path) + 1 + strlen(local.sun_path + 1)) != 0 ||
		connect(fd, (struct sockaddr *)&server, sizeof(server)) != 0 ||
		setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)) != 0 ||
		setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout)) != 0) {
		perror("Connecting ISP control (start a recording with profile 'control')");
		goto done;
	}
	if (send(fd, command, used, 0) != (ssize_t)used) {
		perror("Sending ISP control command");
		goto done;
	}
	received = recv(fd, reply, sizeof(reply) - 1, 0);
	if (received < 0) {
		perror("Waiting for ISP control acknowledgement (outcome unknown; query status)");
		goto done;
	}
	reply[received] = '\0';
	puts(reply);
	result = strncmp(reply, "OK ", 3) == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
done:
	if (close(fd) != 0) {
		perror("Closing ISP control client");
		result = EXIT_FAILURE;
	}
	return result;
}

#endif
