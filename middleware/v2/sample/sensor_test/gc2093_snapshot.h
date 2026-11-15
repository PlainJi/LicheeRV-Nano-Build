#ifndef GC2093_SNAPSHOT_H
#define GC2093_SNAPSHOT_H

#include <pthread.h>
#include <stdatomic.h>

#ifndef GC2093_SNAPSHOT_PATH
#define GC2093_SNAPSHOT_PATH "/run/gc2093-photo.sock"
#endif

static int gc2093_snapshot_fd = -1;
static pthread_t gc2093_snapshot_thread;
static atomic_bool gc2093_snapshot_stopping;

static int gc2093_snapshot_capture(unsigned char **image, size_t *size, CVI_U64 *pts,
	const char **error)
{
	VIDEO_FRAME_INFO_S frame = {0};
	VIDEO_FRAME_S *video = &frame.stVFrame;
	VENC_PARAM_MOD_S module = {.enVencModType = MODTYPE_JPEGE};
	VENC_CHN_ATTR_S attributes = {0};
	VENC_CHN_PARAM_S channel;
	VENC_JPEG_PARAM_S quality;
	VENC_RECV_PIC_PARAM_S receive = {.s32RecvPicNum = 1};
	VENC_CHN_STATUS_S status = {0};
	VENC_STREAM_S stream = {0};
	CVI_U64 requested;
	bool held = false, created = false, receiving = false, acquired = false;
	int result = -1;
	unsigned int attempt, index;
	size_t offset = 0;

#define GC2093_SNAPSHOT_CHECK(call, operation) do { \
	*error = operation; \
	if (gc2093_sdk_check((call), operation) != CVI_SUCCESS) \
		goto cleanup; \
} while (0)

	GC2093_SNAPSHOT_CHECK(CVI_SYS_GetCurPTS(&requested), "Photo current PTS");
	/* Drain the bound channel's old user-queue frames, not its encoder queue. */
	for (attempt = 0; attempt < 6; attempt++) {
		GC2093_SNAPSHOT_CHECK(CVI_VPSS_GetChnFrame(0, 0, &frame, 200), "Photo VPSS GetChnFrame");
		held = true;
		if (video->u64PTS >= requested)
			break;
		held = false;
		GC2093_SNAPSHOT_CHECK(CVI_VPSS_ReleaseChnFrame(0, 0, &frame), "Photo stale frame release");
	}
	*error = "Photo could not obtain a fresh camera frame";
	if (attempt == 6)
		goto cleanup;
	*error = "Expected uncompressed 1920x1080 NV21 photo frame";
	if (video->u32Width != 1920 || video->u32Height != 1080 ||
		video->enPixelFormat != PIXEL_FORMAT_NV21 || video->enCompressMode != COMPRESS_MODE_NONE)
		goto cleanup;
	*pts = video->u64PTS;
	GC2093_SNAPSHOT_CHECK(CVI_VENC_GetModParam(&module), "JPEG GetModParam");
	module.stJpegeModParam.bSingleEsBuf = CVI_FALSE;
	module.stJpegeModParam.u32SingleEsBufSize = 0;
	module.stJpegeModParam.enJpegeFormat = JPEGE_FORMAT_CUSTOM;
	module.stJpegeModParam.JpegMarkerOrder[0] = JPEGE_MARKER_SOI;
	module.stJpegeModParam.JpegMarkerOrder[1] = JPEGE_MARKER_DQT;
	module.stJpegeModParam.JpegMarkerOrder[2] = JPEGE_MARKER_DHT;
	module.stJpegeModParam.JpegMarkerOrder[3] = JPEGE_MARKER_SOF0;
	module.stJpegeModParam.JpegMarkerOrder[4] = JPEGE_MARKER_BUTT;
	GC2093_SNAPSHOT_CHECK(CVI_VENC_SetModParam(&module), "JPEG SetModParam");
	attributes.stVencAttr.enType = PT_JPEG;
	attributes.stVencAttr.u32MaxPicWidth = attributes.stVencAttr.u32PicWidth = 1920;
	attributes.stVencAttr.u32MaxPicHeight = attributes.stVencAttr.u32PicHeight = 1080;
	attributes.stVencAttr.u32BufSize = 4 * 1024 * 1024;
	attributes.stVencAttr.u32Profile = 2;
	attributes.stVencAttr.bByFrame = CVI_TRUE;
	attributes.stVencAttr.bEsBufQueueEn = CVI_TRUE;
	attributes.stVencAttr.bIsoSendFrmEn = CVI_TRUE;
	attributes.stVencAttr.stAttrJpege.enReceiveMode = VENC_PIC_RECEIVE_SINGLE;
	GC2093_SNAPSHOT_CHECK(CVI_VENC_CreateChn(1, &attributes), "JPEG CreateChn");
	created = true;
	GC2093_SNAPSHOT_CHECK(CVI_VENC_GetChnParam(1, &channel), "JPEG GetChnParam");
	channel.stCropCfg.bEnable = CVI_FALSE;
	channel.stCropCfg.stRect.s32X = channel.stCropCfg.stRect.s32Y = 0;
	channel.stCropCfg.stRect.u32Width = 1920;
	channel.stCropCfg.stRect.u32Height = 1080;
	channel.stFrameRate.s32SrcFrmRate = channel.stFrameRate.s32DstFrmRate = 30;
	GC2093_SNAPSHOT_CHECK(CVI_VENC_SetChnParam(1, &channel), "JPEG SetChnParam");
	GC2093_SNAPSHOT_CHECK(CVI_VENC_GetJpegParam(1, &quality), "JPEG GetJpegParam");
	quality.u32Qfactor = 90;
	quality.u32MCUPerECS = 0;
	GC2093_SNAPSHOT_CHECK(CVI_VENC_SetJpegParam(1, &quality), "JPEG SetJpegParam");
	GC2093_SNAPSHOT_CHECK(CVI_VENC_StartRecvFrame(1, &receive), "JPEG StartRecvFrame");
	receiving = true;
	GC2093_SNAPSHOT_CHECK(CVI_VENC_SendFrame(1, &frame, 500), "JPEG SendFrame");
	GC2093_SNAPSHOT_CHECK(CVI_VENC_QueryStatus(1, &status), "JPEG QueryStatus");
	*error = "Invalid JPEG packet count";
	if (!status.u32CurPacks || status.u32CurPacks > 256)
		goto cleanup;
	stream.pstPack = calloc(status.u32CurPacks, sizeof(*stream.pstPack));
	*error = "Allocating JPEG packets failed";
	if (!stream.pstPack)
		goto cleanup;
	stream.u32PackCount = status.u32CurPacks;
	GC2093_SNAPSHOT_CHECK(CVI_VENC_GetStream(1, &stream, 500), "JPEG GetStream");
	acquired = true;
	*error = "Invalid JPEG packets";
	if (!stream.u32PackCount || stream.u32PackCount > status.u32CurPacks)
		goto cleanup;
	*size = 0;
	for (index = 0; index < stream.u32PackCount; index++) {
		VENC_PACK_S *pack = &stream.pstPack[index];

		if (!pack->pu8Addr || pack->u32Offset > pack->u32Len)
			goto cleanup;
		*size += pack->u32Len - pack->u32Offset;
		if (*size > 4 * 1024 * 1024)
			goto cleanup;
	}
	if (!*size)
		goto cleanup;
	*image = malloc(*size);
	*error = "Allocating JPEG image failed";
	if (!*image)
		goto cleanup;
	for (index = 0; index < stream.u32PackCount; index++) {
		VENC_PACK_S *pack = &stream.pstPack[index];
		size_t length = pack->u32Len - pack->u32Offset;

		memcpy(*image + offset, pack->pu8Addr + pack->u32Offset, length);
		offset += length;
	}
	result = 0;
cleanup:
	if (acquired && gc2093_sdk_check(CVI_VENC_ReleaseStream(1, &stream), "JPEG ReleaseStream") != CVI_SUCCESS) {
		*error = "JPEG ReleaseStream failed";
		result = -1;
	}
	if (receiving && gc2093_sdk_check(CVI_VENC_StopRecvFrame(1), "JPEG StopRecvFrame") != CVI_SUCCESS) {
		*error = "JPEG StopRecvFrame failed";
		result = -1;
	}
	if (created && gc2093_sdk_check(CVI_VENC_DestroyChn(1), "JPEG DestroyChn") != CVI_SUCCESS) {
		*error = "JPEG DestroyChn failed";
		result = -1;
	}
	free(stream.pstPack);
	if (held && gc2093_sdk_check(CVI_VPSS_ReleaseChnFrame(0, 0, &frame),
		"Photo VPSS ReleaseChnFrame") != CVI_SUCCESS) {
		*error = "Photo VPSS ReleaseChnFrame failed";
		result = -1;
	}
	if (result != 0) {
		free(*image);
		*image = NULL;
		fprintf(stderr, "%s.\n", *error);
	}
	return result;
#undef GC2093_SNAPSHOT_CHECK
}

static int gc2093_snapshot_send(int fd, const unsigned char *data, size_t size)
{
	while (size) {
		ssize_t written = send(fd, data, size, MSG_NOSIGNAL);

		if (written < 0 && errno == EINTR)
			continue;
		if (written <= 0) {
			perror("Sending photo frame");
			return -1;
		}
		data += written;
		size -= written;
	}
	return 0;
}

static void *gc2093_snapshot_worker(void *unused)
{
	(void)unused;
	while (!atomic_load(&gc2093_snapshot_stopping)) {
		unsigned char header[16] = {'G', 'C', 'J', 'P'}, *image = NULL;
		const char *error = NULL;
		struct timeval timeout = {.tv_sec = 1};
		size_t size = 0;
		CVI_U64 pts = 0;
		unsigned int index;
		int client = accept(gc2093_snapshot_fd, NULL, NULL);

		if (client < 0) {
			if (errno == EINTR)
				continue;
			if (!atomic_load(&gc2093_snapshot_stopping))
				perror("Accepting photo client");
			break;
		}
		if (fcntl(client, F_SETFD, FD_CLOEXEC) != 0 ||
			setsockopt(client, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout)) != 0) {
			perror("Setting photo response timeout");
			close(client);
			continue;
		}
		if (gc2093_snapshot_capture(&image, &size, &pts, &error) != 0) {
			memcpy(header, "GCER", 4);
			size = strlen(error);
			pts = 0;
		}
		for (index = 0; index < 4; index++)
			header[4 + index] = (size >> (index * 8)) & 0xff;
		for (index = 0; index < 8; index++)
			header[8 + index] = (pts >> (index * 8)) & 0xff;
		if (gc2093_snapshot_send(client, header, sizeof(header)) == 0)
			gc2093_snapshot_send(client, image ? image : (const unsigned char *)error, size);
		free(image);
		close(client);
	}
	return NULL;
}

static int gc2093_snapshot_start(void)
{
	struct sockaddr_un address = {.sun_family = AF_UNIX, .sun_path = GC2093_SNAPSHOT_PATH};
	mode_t mask;
	int result;

	gc2093_snapshot_fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
	if (gc2093_snapshot_fd < 0) {
		perror("Creating photo socket");
		return -1;
	}
	mask = umask(0077);
	result = bind(gc2093_snapshot_fd, (struct sockaddr *)&address, sizeof(address));
	umask(mask);
	if (result != 0) {
		perror("Binding photo socket");
		close(gc2093_snapshot_fd);
		gc2093_snapshot_fd = -1;
		return -1;
	}
	if (listen(gc2093_snapshot_fd, 1) != 0) {
		perror("Listening on photo socket");
		goto failure;
	}
	atomic_store(&gc2093_snapshot_stopping, false);
	result = pthread_create(&gc2093_snapshot_thread, NULL, gc2093_snapshot_worker, NULL);
	if (result != 0) {
		fprintf(stderr, "Starting photo worker: %s.\n", strerror(result));
		goto failure;
	}
	return 0;
failure:
	close(gc2093_snapshot_fd);
	gc2093_snapshot_fd = -1;
	if (unlink(GC2093_SNAPSHOT_PATH) != 0)
		perror("Removing failed photo socket");
	return -1;
}

static int gc2093_snapshot_stop(void)
{
	int result = 0, joined;

	if (gc2093_snapshot_fd < 0)
		return 0;
	atomic_store(&gc2093_snapshot_stopping, true);
	if (shutdown(gc2093_snapshot_fd, SHUT_RDWR) != 0) {
		perror("Stopping photo listener");
		result = -1;
	}
	joined = pthread_join(gc2093_snapshot_thread, NULL);
	if (joined != 0) {
		fprintf(stderr, "Joining photo worker: %s.\n", strerror(joined));
		result = -1;
	}
	if (close(gc2093_snapshot_fd) != 0) {
		perror("Closing photo listener");
		result = -1;
	}
	if (unlink(GC2093_SNAPSHOT_PATH) != 0) {
		perror("Removing photo socket");
		result = -1;
	}
	gc2093_snapshot_fd = -1;
	return result;
}

#endif
