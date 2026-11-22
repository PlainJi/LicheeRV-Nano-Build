#ifndef AUO620_BACKLIGHT_H
#define AUO620_BACKLIGHT_H

#include <stdio.h>

static inline int auo620_set_backlight(int level)
{
	const char *path = "/sys/class/misc/mipi-tx/device/backlight_gpio";
	FILE *control = fopen(path, "w");
	int result, observed = -1;

	if (!control) {
		perror(path);
		return -1;
	}
	result = fprintf(control, "%d\n", level) < 0 ? -1 : 0;
	if (fclose(control) != 0)
		result = -1;
	control = fopen(path, "r");
	if (!control) {
		perror(path);
		return -1;
	}
	if (fscanf(control, "%d", &observed) != 1 || observed != level)
		result = -1;
	if (fclose(control) != 0)
		result = -1;
	if (result)
		fprintf(stderr, "Cannot control AUO620 backlight; check driver and pinmux ownership.\n");
	return result;
}

#endif
