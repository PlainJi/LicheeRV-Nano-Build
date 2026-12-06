#!/bin/sh
${CVI_SHOPTS}
#
# Start to insert kernel modules
#
insmod /mnt/system/ko/soph_sys.ko
insmod /mnt/system/ko/soph_base.ko
insmod /mnt/system/ko/soph_rtos_cmdqu.ko
insmod /mnt/system/ko/soph_fast_image.ko
if [ -r /etc/camera-model ] && [ "$(cat /etc/camera-model)" = os04a10 ]; then
	insmod /mnt/system/ko/soph_mipi_rx.ko external_sensor_clock=1 skip_sensor_reset=0
elif [ -r /etc/gc2093-photo.ini ]; then
	insmod /mnt/system/ko/soph_mipi_rx.ko external_sensor_clock=1 skip_sensor_reset=1
else
	insmod /mnt/system/ko/soph_mipi_rx.ko
fi
insmod /mnt/system/ko/soph_snsr_i2c.ko
insmod /mnt/system/ko/soph_vi.ko
insmod /mnt/system/ko/soph_vpss.ko
insmod /mnt/system/ko/soph_dwa.ko
insmod /mnt/system/ko/soph_vo.ko
if [ -r /opt/auo620-test/auo620-test.sh ]; then
	if ! insmod /mnt/system/ko/soph_mipi_tx.ko test_takeover=1 backlight_active=1; then
		echo "AUO620 MIPI driver failed to load" >&2
		exit 1
	fi
else
	insmod /mnt/system/ko/soph_mipi_tx.ko
fi
insmod /mnt/system/ko/soph_rgn.ko

#insmod /mnt/system/ko/soph_wdt.ko
insmod /mnt/system/ko/soph_clock_cooling.ko

insmod /mnt/system/ko/soph_tpu.ko
insmod /mnt/system/ko/soph_vcodec.ko
insmod /mnt/system/ko/soph_jpeg.ko
insmod /mnt/system/ko/soph_vc_driver.ko MaxVencChnNum=9 MaxVdecChnNum=9
#insmod /mnt/system/ko/soph_rtc.ko
insmod /mnt/system/ko/soph_ive.ko

echo 3 > /proc/sys/vm/drop_caches
dmesg -n 4

#usb hub control
#/etc/uhubon.sh host

exit $?
