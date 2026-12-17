import json
import os
import shutil
import subprocess
import time
import unittest

from helpers import FAKE_TAG, TmpCase, fake_media, fake_media_tools, make_tmp, media_argv


class FakeMediaCase(TmpCase):
    def setUp(self):
        self.dir = os.path.realpath(make_tmp())
        self.bin = fake_media_tools(os.path.join(self.dir, "fake bin"))
        self.env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ.get("PATH", ""))

    def put(self, name, data):
        path = os.path.join(self.dir, name)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def read(self, path):
        with open(path, "rb") as handle:
            return handle.read()

    def run_tool(self, argv):
        argv = list(argv)
        if os.name == "nt" and argv:
            resolved = shutil.which(argv[0], path=self.env["PATH"])
            if resolved:
                argv[0] = resolved
        return subprocess.run(argv, capture_output=True, text=True, env=self.env)

    def probe(self, path):
        result = self.run_tool(media_argv("probe", src=path))
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def exif(self, *args):
        result = self.run_tool(["exiftool", "-json", "-n"] + list(args))
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_probe_reads_what_fake_media_says(self):
        clip = self.put("a clip.mp4", fake_media("mp4", width=1920, height=1080, fps="50/1", frames=150))
        data = self.probe(clip)
        video = data["streams"][0]
        self.assertEqual((video["codec_type"], video["width"], video["height"]), ("video", 1920, 1080))
        self.assertEqual((video["r_frame_rate"], video["avg_frame_rate"]), ("50/1", "50/1"))
        self.assertEqual(video["nb_frames"], "150")
        self.assertEqual(data["format"]["duration"], "3.000000")
        self.assertEqual([s for s in data["streams"] if s["codec_type"] == "audio"], [])

    def test_probe_refuses_a_real_text_file(self):
        text = self.put("notes.mp4", b"just words\n")
        result = self.run_tool(media_argv("probe", src=text))
        self.assertEqual(result.returncode, 1)
        self.assertIn("Invalid data found when processing input", result.stderr)

    def test_cut_counts_frames(self):
        src = self.put("src.mp4", fake_media("mp4", width=1920, height=1080, fps="50/1", frames=500))
        out = os.path.join(self.dir, "cut.mp4")
        result = self.run_tool(media_argv("cut", start="1.000", src=src, filters="setpts=2*PTS,fps=25",
                                          frames="50", out=out))
        self.assertEqual(result.returncode, 0, result.stderr)
        video = self.probe(out)["streams"][0]
        self.assertEqual((video["nb_frames"], video["r_frame_rate"]), ("50", "25/1"))
        self.assertEqual((video["width"], video["height"]), (1920, 1080))

    def test_concat_sums(self):
        lines = []
        for n in range(3):
            path = self.put("part %d.mp4" % n, fake_media("mp4", width=640, height=360, fps="25/1", frames=50))
            lines.append("file '%s'\n" % path)
        listing = self.put("list.txt", "".join(lines).encode())
        out = os.path.join(self.dir, "joined.mp4")
        result = self.run_tool(media_argv("concat", list=listing, out=out))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.probe(out)["streams"][0]["nb_frames"], "150")

    def test_n_refuses_and_y_is_unknown(self):
        src = self.put("src.mp4", fake_media("mp4", width=640, height=360, fps="25/1", frames=50))
        before = self.read(src)
        argv = media_argv("frame", at="0.5", src=src, filters="scale=320:-2", out=src)
        result = self.run_tool(argv)
        self.assertEqual(result.returncode, 239)
        self.assertIn("File '%s' already exists. Exiting." % src, result.stderr)
        self.assertEqual(self.read(src), before)
        result = self.run_tool([("-y" if arg == "-n" else arg) for arg in argv])
        self.assertEqual(result.returncode, 2)
        self.assertIn("fake ffmpeg: unknown arguments", result.stderr)
        self.assertEqual(self.read(src), before)

    def test_strip_form(self):
        a = self.put("a.jpg", fake_media("jpg", width=320, height=180))
        b = self.put("b.jpg", fake_media("jpg", width=320, height=180))
        out = os.path.join(self.dir, "strip.jpg")
        result = self.run_tool(media_argv("strip", a=a, b=b, c=a, out=out))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read(out)[:3], b"\xff\xd8\xff")
        stream = self.probe(out)["streams"][0]
        self.assertEqual((stream["width"], stream["height"]), (960, 180))
        self.assertEqual(self.run_tool(media_argv("strip", a=a, b=b, c=a, out=out)).returncode, 239)
        text = self.put("text.jpg", b"not a picture\n")
        bad = os.path.join(self.dir, "bad.jpg")
        result = self.run_tool(media_argv("strip", a=a, b=text, c=a, out=bad))
        self.assertEqual(result.returncode, 69)
        self.assertIn("Nothing was written into output file", result.stderr)
        self.assertFalse(os.path.exists(bad))
        tall = self.put("tall.jpg", fake_media("jpg", width=320, height=240))
        result = self.run_tool(media_argv("strip", a=a, b=b, c=tall, out=bad))
        self.assertEqual(result.returncode, 234)
        self.assertFalse(os.path.exists(bad))

    def test_frame_past_the_end_writes_nothing(self):
        src = self.put("short.mp4", fake_media("mp4", width=640, height=360, fps="25/1", frames=3, nb_frames=9))
        self.assertEqual(self.probe(src)["streams"][0]["nb_frames"], "9")
        out = os.path.join(self.dir, "frame.jpg")
        result = self.run_tool(media_argv("frame", at="0.12", src=src, filters="scale=320:-2", out=out))
        self.assertEqual(result.returncode, 234)
        self.assertIn("Nothing was written into output file", result.stderr)
        self.assertFalse(os.path.exists(out))
        result = self.run_tool(media_argv("frame", at="0.08", src=src, filters="scale=320:-2", out=out))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_frame_seek_to_the_last_frame(self):
        src = self.put("nine.mp4", fake_media("mp4", width=640, height=360, fps="30/1", frames=9))
        for at, code in (("0.267", 234), ("0.266666", 0)):
            out = os.path.join(self.dir, "frame %s.jpg" % at)
            result = self.run_tool(media_argv("frame", at=at, src=src, filters="scale=320:-2", out=out))
            self.assertEqual((result.returncode, os.path.exists(out)), (code, code == 0), result.stderr)

    def test_frame_of_a_broken_clip_breaks_the_strip(self):
        src = self.put("bad.mp4", fake_media("mp4", width=640, height=360, fps="25/1", frames=50, broken=True))
        frame = os.path.join(self.dir, "frame.jpg")
        self.assertEqual(self.run_tool(media_argv("frame", at="0.5", src=src, filters="scale=320:-2",
                                                  out=frame)).returncode, 0)
        out = os.path.join(self.dir, "strip.jpg")
        result = self.run_tool(media_argv("strip", a=frame, b=frame, c=frame, out=out))
        self.assertEqual(result.returncode, 69)
        self.assertFalse(os.path.exists(out))

    def test_ebur128_lines(self):
        loud = self.put("loud.mp4", fake_media("mp4", width=640, height=360, fps="25/1", frames=50,
                                                audio={"loudness": -21.8, "peak": -18.0}))
        result = self.run_tool(media_argv("ebur128", src=loud))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("    I:         -21.8 LUFS\n", result.stderr)
        self.assertIn("    Peak:      -18.0 dBFS\n", result.stderr)
        quiet = self.put("quiet.mp4", fake_media("mp4", width=640, height=360, fps="25/1", frames=50))
        result = self.run_tool(media_argv("ebur128", src=quiet))
        self.assertEqual(result.returncode, 0)
        self.assertNotIn("Summary", result.stderr)

    def test_loudnorm_second_pass_lands_on_target(self):
        clip = self.put("clip.mp4", fake_media("mp4", width=640, height=360, fps="25/1", frames=50))
        sound = self.put("sound.wav", fake_media("wav", seconds=3, audio={"loudness": -21.8, "peak": -18.0}))
        first = self.run_tool(media_argv("loudnorm", sound=sound,
                                         filters="apad,atrim=0:2,loudnorm=I=-14:TP=-2.5:LRA=11:print_format=json"))
        self.assertEqual(first.returncode, 0, first.stderr)
        measured = json.loads(first.stderr[first.stderr.index("{"):])
        self.assertEqual((measured["input_i"], measured["input_tp"]), ("-21.80", "-18.00"))
        out = os.path.join(self.dir, "out.mp4")
        second = ("apad,atrim=0:2,loudnorm=I=-14:TP=-2.5:LRA=11:measured_I=%s:measured_TP=%s:measured_LRA=%s"
                  ":measured_thresh=%s:offset=%s:linear=true" % (
                      measured["input_i"], measured["input_tp"], measured["input_lra"],
                      measured["input_thresh"], measured["target_offset"]))
        result = self.run_tool(media_argv("sound", video=clip, sound=sound, filters=second, frames="50", out=out))
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_tool(media_argv("ebur128", src=out))
        self.assertIn("    I:         -14.0 LUFS\n", result.stderr)
        self.assertIn("    Peak:       -2.5 dBFS\n", result.stderr)

    def test_xerror_on_broken(self):
        good = self.put("good.mp4", fake_media("mp4", width=640, height=360, fps="25/1", frames=50))
        bad = self.put("bad.mp4", fake_media("mp4", width=640, height=360, fps="25/1", frames=50, broken=True))
        self.assertEqual(self.run_tool(media_argv("decode", src=good)).returncode, 0)
        self.assertEqual(self.run_tool(media_argv("decode", src=bad)).returncode, 183)

    def test_still_turn_and_drop_tags(self):
        src = self.put("big.jpg", fake_media("jpg", width=6000, height=4000,
                                             tags={"Orientation": 6, "Artist": "the owner", "GPSLatitude": 1.5}))
        out = os.path.join(self.dir, "small.jpg")
        filters = "transpose=1,scale=w=2048:h=2048:force_original_aspect_ratio=decrease"
        argv = media_argv("still", src=src, filters=filters, quality="2", out=out)
        result = self.run_tool(argv)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.exif("-ImageWidth", "-ImageHeight", "-Orientation", "-Artist", "-GPSLatitude", out),
                         [{"SourceFile": out, "ImageWidth": 1365, "ImageHeight": 2048}])
        os.remove(out)
        result = self.run_tool([arg for arg in argv if arg != "-noautorotate"])
        self.assertEqual(result.returncode, 2)
        self.assertFalse(os.path.exists(out))
        result = self.run_tool(media_argv("still", src=src, filters="crop=7000:10:0:0:exact=1," + filters.split(",")[1],
                                          quality="2", out=out))
        self.assertEqual(result.returncode, 234)
        self.assertIn("Invalid too big or non positive size for width '7000' or height '10'", result.stderr)
        self.assertFalse(os.path.exists(out))

    def test_output_made_while_sleeping_is_kept(self):
        src = self.put("src.mp4", fake_media("mp4", width=640, height=360, fps="25/1", frames=50))
        out = os.path.join(self.dir, "frame.jpg")
        env = dict(self.env, FAKE_FFMPEG_SLEEP="1")
        argv = media_argv("frame", at="0.5", src=src, filters="scale=320:-2", out=out)
        if os.name == "nt":
            argv = [shutil.which(argv[0], path=env["PATH"]) or argv[0]] + argv[1:]
        process = subprocess.Popen(argv, stderr=subprocess.PIPE, text=True, env=env)
        time.sleep(0.4)
        with open(out, "wb") as handle:
            handle.write(b"made by someone else")
        _, stderr = process.communicate()
        self.assertEqual(process.returncode, 239)
        self.assertIn("File '%s' already exists. Exiting." % out, stderr)
        self.assertEqual(self.read(out), b"made by someone else")

    def test_exiftool_edits_keep_the_padding(self):
        profile = "a wide-gamut profile " * 400
        plain = self.put("plain.jpg", fake_media("jpg", width=6000, height=4000, min_bytes=5000,
                                                 tags={"Artist": "the owner", "GPSLatitude": 1.5}))
        wide = self.put("wide.jpg", fake_media("jpg", width=6000, height=4000, min_bytes=5000,
                                               tags={"ICC_Profile": profile}))
        filters = "scale=w=2048:h=2048:force_original_aspect_ratio=decrease"
        edit = ["exiftool", "-q", "-overwrite_original"]
        for src in (plain, wide):
            out = os.path.join(self.dir, "out-" + os.path.basename(src))
            result = self.run_tool(media_argv("still", src=src, quality="2", out=out, filters=filters))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(os.path.getsize(out), 5000)
            for copied in (["-Artist", "-Copyright", "-gps:all"], ["-ICC_Profile"]):
                before = os.path.getsize(out)
                self.assertEqual(self.run_tool(edit + ["-tagsFromFile", src] + copied + [out]).returncode, 0)
                self.assertGreaterEqual(os.path.getsize(out), before)
            before = os.path.getsize(out)
            self.assertEqual(self.run_tool(edit + ["-gps:all=", out]).returncode, 0)
            self.assertEqual(os.path.getsize(out), before)
        self.assertGreater(os.path.getsize(out), 5000)
        self.assertEqual(self.exif("-Artist", "-GPSLatitude", os.path.join(self.dir, "out-plain.jpg")),
                         [{"SourceFile": os.path.join(self.dir, "out-plain.jpg"), "Artist": "the owner"}])

    def test_typed_values_are_checked(self):
        src = self.put("src.mp4", fake_media("mp4", width=640, height=360, fps="25/1", frames=50))
        out = os.path.join(self.dir, "cut.mp4")
        for start, frames in (("garbage", "10"), ("1.5", "x"), ("1.5", "0")):
            result = self.run_tool(media_argv("cut", start=start, src=src, filters="setpts=1*PTS,fps=25",
                                              frames=frames, out=out))
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stderr, "fake ffmpeg: unknown arguments\n")
            self.assertFalse(os.path.exists(out))
        result = self.run_tool(media_argv("still", src=src, quality="high", out=out + ".jpg",
                                          filters="scale=w=20:h=20:force_original_aspect_ratio=decrease"))
        self.assertEqual(result.stderr, "fake ffmpeg: unknown arguments\n")

    def test_exiftool_tags_copy_and_gps_removal(self):
        src = self.put("src.jpg", fake_media("jpg", width=600, height=400, tags={
            "Artist": "the owner", "Copyright": "the owner", "GPSLatitude": 1.5, "Orientation": 6}))
        dst = self.put("dst.jpg", fake_media("jpg", width=300, height=200))
        tags = ("-Artist", "-Copyright", "-GPSLatitude", "-Orientation", dst)
        self.assertEqual(self.exif(*tags), [{"SourceFile": dst}])
        base = ["exiftool", "-q", "-overwrite_original", "-tagsFromFile", src]
        self.assertEqual(self.run_tool(base + ["-Artist", "-Copyright", dst]).returncode, 0)
        self.assertEqual(self.exif(*tags), [{"SourceFile": dst, "Artist": "the owner", "Copyright": "the owner"}])
        self.assertEqual(self.run_tool(base + ["-Artist", "-Copyright", "-gps:all", dst]).returncode, 0)
        self.assertEqual(self.exif(*tags)[0]["GPSLatitude"], 1.5)
        self.assertEqual(self.run_tool(["exiftool", "-q", "-overwrite_original", "-gps:all=", dst]).returncode, 0)
        self.assertEqual(self.exif(*tags), [{"SourceFile": dst, "Artist": "the owner", "Copyright": "the owner"}])
        self.assertEqual(self.run_tool(["exiftool", "-y", dst]).returncode, 2)

    def test_exiftool_preview(self):
        raw = self.put("a.cr3", fake_media("cr3", width=6000, height=4000, preview={"width": 1620, "height": 1080}))
        plain = self.put("b.nef", fake_media("nef", width=6000, height=4000))
        exiftool = (shutil.which("exiftool", path=self.env["PATH"]) or "exiftool") if os.name == "nt" else "exiftool"
        result = subprocess.run([exiftool, "-b", "-PreviewImage", raw], capture_output=True, env=self.env)
        self.assertEqual(result.returncode, 0)
        self.assertTrue(result.stdout.startswith(b"\xff\xd8\xff"))
        self.assertIn(FAKE_TAG, result.stdout)
        result = subprocess.run([exiftool, "-b", "-JpgFromRaw", plain], capture_output=True, env=self.env)
        self.assertEqual(result.stdout, b"")

    def test_exiftool_text_named_jpg_is_txt(self):
        text = self.put("photo.jpg", b"not a picture\n")
        png = self.put("p.png", fake_media("png", width=10, height=10))
        self.assertEqual(self.exif("-FileType", "-ImageWidth", text, png), [
            {"SourceFile": text, "FileType": "TXT"},
            {"SourceFile": png, "FileType": "PNG", "ImageWidth": 10}])

    def test_calls_are_logged(self):
        log = os.path.join(self.dir, "calls.log")
        self.env["FAKE_MEDIA_LOG"] = log
        self.run_tool(["ffprobe", "-version"])
        with open(log, encoding="utf-8") as handle:
            self.assertEqual([json.loads(line) for line in handle], [["ffprobe", "-version"]])


if __name__ == "__main__":
    unittest.main()
