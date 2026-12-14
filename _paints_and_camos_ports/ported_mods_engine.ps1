param(
    [Parameter(Mandatory = $true)][ValidateSet('install', 'remove')][string]$Action,
    [Parameter(Mandatory = $true)][string]$ModId,
    [Parameter(Mandatory = $true)][string]$ModRoot,
    [string]$GameDir = (Split-Path -Parent $ModRoot)
)
$ErrorActionPreference = 'Stop'
$EngineVersion = 2
$Version = '0.9.22.0.1'
if (Get-Process -Name 'WorldOfTanks', 'offline_worker_starter', 'wot-0.9.22-offline-battles' -ErrorAction SilentlyContinue) {
    throw 'Close the game and the offline launcher first.'
}
if (-not (Test-Path -LiteralPath (Join-Path $GameDir 'WorldOfTanks.exe'))) {
    throw "There is no WorldOfTanks.exe in $GameDir. Put the mod folder into the game folder or pass -GameDir."
}
$ModRoot = (Resolve-Path -LiteralPath $ModRoot).Path
$GameDir = (Resolve-Path -LiteralPath $GameDir).Path
$Root = Join-Path $GameDir "res_mods\$Version"
$StateDir = Join-Path $GameDir '_ported_mods'
$PartsDir = Join-Path $StateDir 'parts'
$StockDir = Join-Path $StateDir 'stock'
$FilesDir = Join-Path $StateDir 'files'
$ModsPath = Join-Path $StateDir 'mods.txt'
$WrittenPath = Join-Path $StateDir 'written.txt'
$Latin1 = [Text.Encoding]::GetEncoding(28591)
$Utf8 = New-Object Text.UTF8Encoding($false)

$MergeCode = @'
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

public class BwNode
{
    public string Name;
    public string Text = "";
    public List<BwNode> Children = new List<BwNode>();
    public BwNode(string name) { Name = name; }
    public BwNode Get(string name)
    {
        foreach (BwNode child in Children) { if (child.Name == name) { return child; } }
        return null;
    }
    public int IndexOf(string name)
    {
        for (int i = 0; i < Children.Count; i++) { if (Children[i].Name == name) { return i; } }
        return -1;
    }
    public BwNode Clone()
    {
        BwNode copy = new BwNode(Name);
        copy.Text = Text;
        foreach (BwNode child in Children) { copy.Children.Add(child.Clone()); }
        return copy;
    }
}

public static class PortedMerge
{
    public static List<string> Warnings = new List<string>();
    static readonly Regex Tag = new Regex(@"<(/?)([^<>\s/]+)\s*>");
    static readonly Regex Entry = new Regex(@"<SubTexture>\s*<name>\s*([^<]+?)\s*</name>\s*<x>\s*(\d+)\s*</x>\s*<y>\s*(\d+)\s*</y>\s*<width>\s*(\d+)\s*</width>\s*<height>\s*(\d+)\s*</height>\s*</SubTexture>");
    const int Padding = 1;
    static readonly string[] Containers = new string[] { "ids", "shared", "icons" };

    public static BwNode Parse(string text)
    {
        Stack<BwNode> stack = new Stack<BwNode>();
        BwNode root = null;
        int position = 0;
        foreach (Match match in Tag.Matches(text))
        {
            string between = text.Substring(position, match.Index - position);
            if (stack.Count > 0 && stack.Peek().Children.Count == 0) { stack.Peek().Text += between; }
            position = match.Index + match.Length;
            if (match.Groups[1].Value == "/")
            {
                BwNode done = stack.Pop();
                if (done.Name != match.Groups[2].Value) { throw new InvalidDataException("</" + match.Groups[2].Value + "> closes <" + done.Name + ">"); }
                done.Text = Unescape(done.Text.Trim());
                if (stack.Count == 0) { root = done; }
            }
            else
            {
                BwNode node = new BwNode(match.Groups[2].Value);
                if (stack.Count > 0) { stack.Peek().Children.Add(node); }
                stack.Push(node);
            }
        }
        if (root == null || stack.Count > 0) { throw new InvalidDataException("not a complete XML section"); }
        return root;
    }

    static string Unescape(string text) { return text.Replace("&lt;", "<").Replace("&gt;", ">").Replace("&amp;", "&"); }
    static string Escape(string text) { return text.Replace("&", "&amp;").Replace("<", "&lt;").Replace(">", "&gt;"); }

    public static string Dump(BwNode node)
    {
        StringBuilder builder = new StringBuilder();
        DumpNode(node, 0, builder);
        return builder.ToString();
    }

    static void DumpNode(BwNode node, int indent, StringBuilder builder)
    {
        string tabs = new string('\t', indent);
        if (node.Children.Count == 0)
        {
            builder.Append(tabs).Append('<').Append(node.Name).Append(">\t").Append(Escape(node.Text)).Append("\t</").Append(node.Name).Append(">\n");
            return;
        }
        builder.Append(tabs).Append('<').Append(node.Name).Append('>');
        if (node.Text.Length > 0) { builder.Append('\t').Append(Escape(node.Text)); }
        builder.Append('\n');
        foreach (BwNode child in node.Children) { DumpNode(child, indent + 1, builder); }
        builder.Append(tabs).Append("</").Append(node.Name).Append(">\n");
    }

    static void Union(BwNode into, BwNode from)
    {
        foreach (BwNode child in from.Children)
        {
            int at = into.IndexOf(child.Name);
            if (at < 0) { into.Children.Add(child.Clone()); } else { into.Children[at] = child.Clone(); }
        }
    }

    static HashSet<string> Fed(BwNode nodes)
    {
        HashSet<string> fed = new HashSet<string>();
        foreach (BwNode node in nodes.Children)
        {
            BwNode lines = node.Get("lines");
            if (lines == null) { continue; }
            foreach (BwNode line in lines.Children) { fed.Add(line.Name); }
        }
        return fed;
    }

    static void AddMissing(BwNode owner, BwNode from, HashSet<string> fed)
    {
        BwNode into = owner.Get("lines");
        foreach (BwNode child in from.Children)
        {
            if (fed.Contains(child.Name)) { continue; }
            if (into == null) { into = new BwNode("lines"); owner.Children.Add(into); }
            if (into.IndexOf(child.Name) < 0) { into.Children.Add(child.Clone()); }
        }
    }

    static void CheckIds(IEnumerable<BwNode> items, Func<BwNode, string> id, string label)
    {
        Dictionary<string, string> seen = new Dictionary<string, string>();
        foreach (BwNode item in items)
        {
            string value = id(item);
            if (value == null) { continue; }
            string other;
            if (seen.TryGetValue(value, out other)) { Warnings.Add(label + ": " + other + " and " + item.Name + " share id " + value); }
            else { seen[value] = item.Name; }
        }
    }

    static string ChildText(BwNode node, string name)
    {
        BwNode child = node.Get(name);
        return child == null ? null : child.Text;
    }

    public static string MergeList(string[] texts, string label)
    {
        BwNode result = Parse(texts[0]);
        for (int i = 1; i < texts.Length; i++) { Union(result, Parse(texts[i])); }
        CheckIds(result.Children, delegate(BwNode item) { return ChildText(item, "id"); }, label);
        return Dump(result);
    }

    public static string MergeComponents(string[] texts, string label)
    {
        BwNode result = Parse(texts[0]);
        for (int i = 1; i < texts.Length; i++)
        {
            foreach (BwNode child in Parse(texts[i]).Children)
            {
                int at = result.IndexOf(child.Name);
                if (at < 0) { result.Children.Add(child.Clone()); }
                else if (Array.IndexOf(Containers, child.Name) >= 0) { Union(result.Children[at], child); }
                else { result.Children[at] = child.Clone(); }
            }
        }
        BwNode ids = result.Get("ids");
        if (ids != null) { CheckIds(ids.Children, delegate(BwNode item) { return item.Text; }, label); }
        else { CheckIds(result.Children, delegate(BwNode item) { return ChildText(item, "id"); }, label); }
        return Dump(result);
    }

    public static string MergeShared(string[] texts)
    {
        BwNode result = Parse(texts[texts.Length - 1]);
        BwNode available = result.Get("available-nations");
        if (available == null) { return Dump(result); }
        List<BwNode> lists = new List<BwNode>();
        foreach (string text in texts)
        {
            BwNode list = Parse(text).Get("available-nations");
            if (list != null) { lists.Add(list); }
        }
        int longest = 0;
        for (int i = 0; i < lists.Count; i++) { if (lists[i].Children.Count >= lists[longest].Children.Count) { longest = i; } }
        List<string> order = new List<string>();
        foreach (BwNode nation in lists[longest].Children) { if (!order.Contains(nation.Text)) { order.Add(nation.Text); } }
        foreach (BwNode list in lists)
        {
            foreach (BwNode nation in list.Children) { if (!order.Contains(nation.Text)) { order.Add(nation.Text); } }
        }
        available.Children.Clear();
        foreach (string nation in order) { BwNode node = new BwNode("nation"); node.Text = nation; available.Children.Add(node); }
        return Dump(result);
    }

    static int Number(BwNode node, string name) { return int.Parse(node.Get(name).Text.Trim()); }

    static HashSet<long> Blocked(BwNode nodes)
    {
        HashSet<long> cells = new HashSet<long>();
        Dictionary<string, int[]> where = new Dictionary<string, int[]>();
        foreach (BwNode node in nodes.Children)
        {
            int[] cell = new int[] { Number(node, "row"), Number(node, "column") };
            where[node.Name] = cell;
            cells.Add(cell[0] * 1000L + cell[1]);
        }
        foreach (BwNode node in nodes.Children)
        {
            BwNode lines = node.Get("lines");
            if (lines == null) { continue; }
            foreach (BwNode line in lines.Children)
            {
                int[] to;
                if (!where.TryGetValue(line.Name, out to)) { continue; }
                int[] from = where[node.Name];
                int low = Math.Min(from[1], to[1]);
                int high = Math.Max(from[1], to[1]);
                for (int column = low + 1; column < high; column++)
                {
                    double share = (double)(column - from[1]) / (to[1] - from[1]);
                    cells.Add((long)Math.Round(from[0] + (to[0] - from[0]) * share, MidpointRounding.ToEven) * 1000L + column);
                }
            }
        }
        return cells;
    }

    public static string MergeTree(string[] texts)
    {
        List<BwNode> trees = texts.Select(Parse).ToList();
        int best = 0;
        for (int i = 0; i < trees.Count; i++)
        {
            if (trees[i].Get("nodes").Children.Count >= trees[best].Get("nodes").Children.Count) { best = i; }
        }
        BwNode result = trees[best].Clone();
        BwNode nodes = result.Get("nodes");
        HashSet<string> fed = Fed(nodes);
        BwNode grid = result.Get("grid");
        int rows = Number(grid, "rows");
        int columns = Number(grid, "columns");
        for (int i = 0; i < trees.Count; i++)
        {
            if (i == best) { continue; }
            foreach (BwNode node in trees[i].Get("nodes").Children)
            {
                BwNode mine = nodes.Get(node.Name);
                BwNode theirLines = node.Get("lines");
                if (mine != null)
                {
                    if (theirLines == null) { continue; }
                    BwNode myLines = mine.Get("lines");
                    if (i < best) { AddMissing(mine, theirLines, fed); } else if (myLines == null) { mine.Children.Add(theirLines.Clone()); } else { Union(myLines, theirLines); }
                    continue;
                }
                HashSet<long> cells = Blocked(nodes);
                int column = Number(node, "column");
                if (column > columns) { columns = column; }
                int row = 0;
                int own = Number(node, "row");
                if (own >= 1 && !cells.Contains(own * 1000L + column))
                {
                    row = own;
                    if (own > rows) { rows = own; }
                }
                for (int candidate = 1; row == 0 && candidate <= rows; candidate++)
                {
                    if (!cells.Contains(candidate * 1000L + column)) { row = candidate; break; }
                }
                if (row == 0) { rows += 1; row = rows; }
                BwNode added = new BwNode(node.Name);
                BwNode rowNode = new BwNode("row"); rowNode.Text = row.ToString();
                BwNode columnNode = new BwNode("column"); columnNode.Text = column.ToString();
                added.Children.Add(rowNode);
                added.Children.Add(columnNode);
                if (theirLines != null) { added.Children.Add(theirLines.Clone()); }
                nodes.Children.Add(added);
            }
        }
        HashSet<string> names = new HashSet<string>(nodes.Children.Select(delegate(BwNode node) { return node.Name; }));
        foreach (BwNode node in nodes.Children)
        {
            BwNode lines = node.Get("lines");
            if (lines == null) { continue; }
            lines.Children.RemoveAll(delegate(BwNode line) { return !names.Contains(line.Name); });
            if (lines.Children.Count == 0) { node.Children.Remove(lines); }
        }
        grid.Get("rows").Text = rows.ToString();
        grid.Get("columns").Text = columns.ToString();
        return Dump(result);
    }

    public static byte[] MergeMo(byte[][] files)
    {
        Encoding latin = Encoding.GetEncoding(28591);
        Dictionary<string, byte[]> entries = new Dictionary<string, byte[]>(StringComparer.Ordinal);
        foreach (byte[] data in files)
        {
            if (BitConverter.ToUInt32(data, 0) != 0x950412de) { throw new InvalidDataException("not a .mo file"); }
            int count = BitConverter.ToInt32(data, 8);
            int keys = BitConverter.ToInt32(data, 12);
            int values = BitConverter.ToInt32(data, 16);
            for (int i = 0; i < count; i++)
            {
                int keyLength = BitConverter.ToInt32(data, keys + i * 8);
                int keyAt = BitConverter.ToInt32(data, keys + i * 8 + 4);
                int valueLength = BitConverter.ToInt32(data, values + i * 8);
                int valueAt = BitConverter.ToInt32(data, values + i * 8 + 4);
                byte[] value = new byte[valueLength];
                Array.Copy(data, valueAt, value, 0, valueLength);
                entries[latin.GetString(data, keyAt, keyLength)] = value;
            }
        }
        List<string> order = entries.Keys.ToList();
        order.Sort(StringComparer.Ordinal);
        int n = order.Count;
        int position = 28 + n * 16;
        MemoryStream tables = new MemoryStream();
        MemoryStream blob = new MemoryStream();
        BinaryWriter tableWriter = new BinaryWriter(tables);
        foreach (string key in order)
        {
            byte[] raw = latin.GetBytes(key);
            tableWriter.Write(raw.Length);
            tableWriter.Write(position + (int)blob.Length);
            blob.Write(raw, 0, raw.Length);
            blob.WriteByte(0);
        }
        foreach (string key in order)
        {
            byte[] raw = entries[key];
            tableWriter.Write(raw.Length);
            tableWriter.Write(position + (int)blob.Length);
            blob.Write(raw, 0, raw.Length);
            blob.WriteByte(0);
        }
        MemoryStream output = new MemoryStream();
        BinaryWriter writer = new BinaryWriter(output);
        writer.Write(0x950412de);
        writer.Write(0);
        writer.Write(n);
        writer.Write(28);
        writer.Write(28 + n * 8);
        writer.Write(0);
        writer.Write(0);
        writer.Write(tables.ToArray());
        writer.Write(blob.ToArray());
        return output.ToArray();
    }

    class Picture
    {
        public int Width;
        public int Height;
        public byte[] Pixels;
    }

    static uint[] crcTable;

    static uint Crc(byte[] data, int offset, int count, uint crc)
    {
        if (crcTable == null)
        {
            crcTable = new uint[256];
            for (uint n = 0; n < 256; n++)
            {
                uint c = n;
                for (int k = 0; k < 8; k++) { c = (c & 1) != 0 ? 0xEDB88320u ^ (c >> 1) : c >> 1; }
                crcTable[n] = c;
            }
        }
        for (int i = offset; i < offset + count; i++) { crc = crcTable[(crc ^ data[i]) & 0xFF] ^ (crc >> 8); }
        return crc;
    }

    static int BigEndian(byte[] data, int at) { return (data[at] << 24) | (data[at + 1] << 16) | (data[at + 2] << 8) | data[at + 3]; }

    static Picture ReadPng(string path)
    {
        byte[] data = File.ReadAllBytes(path);
        int at = 8;
        int width = 0, height = 0;
        MemoryStream compressed = new MemoryStream();
        while (at < data.Length)
        {
            int length = BigEndian(data, at);
            string type = Encoding.ASCII.GetString(data, at + 4, 4);
            if (type == "IHDR")
            {
                width = BigEndian(data, at + 8);
                height = BigEndian(data, at + 12);
                if (data[at + 16] != 8 || data[at + 17] != 6 || data[at + 20] != 0) { throw new InvalidDataException(path + " is not an 8-bit RGBA PNG without interlacing"); }
            }
            else if (type == "IDAT") { compressed.Write(data, at + 8, length); }
            else if (type == "IEND") { break; }
            at += length + 12;
        }
        byte[] packed = compressed.ToArray();
        int stride = width * 4;
        byte[] raw = new byte[(stride + 1) * height];
        using (DeflateStream inflate = new DeflateStream(new MemoryStream(packed, 2, packed.Length - 2), CompressionMode.Decompress))
        {
            int read = 0;
            while (read < raw.Length)
            {
                int got = inflate.Read(raw, read, raw.Length - read);
                if (got <= 0) { throw new InvalidDataException(path + " ends early"); }
                read += got;
            }
        }
        byte[] pixels = new byte[stride * height];
        for (int y = 0; y < height; y++)
        {
            int filter = raw[y * (stride + 1)];
            int source = y * (stride + 1) + 1;
            int row = y * stride;
            for (int x = 0; x < stride; x++)
            {
                int left = x >= 4 ? pixels[row + x - 4] : 0;
                int up = y > 0 ? pixels[row - stride + x] : 0;
                int corner = (x >= 4 && y > 0) ? pixels[row - stride + x - 4] : 0;
                int value = raw[source + x];
                switch (filter)
                {
                    case 0: break;
                    case 1: value += left; break;
                    case 2: value += up; break;
                    case 3: value += (left + up) / 2; break;
                    case 4:
                        int p = left + up - corner;
                        int pa = Math.Abs(p - left), pb = Math.Abs(p - up), pc = Math.Abs(p - corner);
                        value += (pa <= pb && pa <= pc) ? left : (pb <= pc ? up : corner);
                        break;
                    default: throw new InvalidDataException(path + " uses PNG filter " + filter);
                }
                pixels[row + x] = (byte)value;
            }
        }
        Picture picture = new Picture();
        picture.Width = width;
        picture.Height = height;
        picture.Pixels = pixels;
        return picture;
    }

    static void Chunk(Stream output, string type, byte[] body)
    {
        byte[] head = Encoding.ASCII.GetBytes(type);
        byte[] size = new byte[] { (byte)(body.Length >> 24), (byte)(body.Length >> 16), (byte)(body.Length >> 8), (byte)body.Length };
        output.Write(size, 0, 4);
        output.Write(head, 0, 4);
        output.Write(body, 0, body.Length);
        uint crc = Crc(body, 0, body.Length, Crc(head, 0, 4, 0xFFFFFFFFu)) ^ 0xFFFFFFFFu;
        output.Write(new byte[] { (byte)(crc >> 24), (byte)(crc >> 16), (byte)(crc >> 8), (byte)crc }, 0, 4);
    }

    static void WritePng(string path, Picture picture)
    {
        int stride = picture.Width * 4;
        byte[] raw = new byte[(stride + 1) * picture.Height];
        for (int y = 0; y < picture.Height; y++)
        {
            int row = y * stride;
            int target = y * (stride + 1);
            raw[target] = 1;
            for (int x = 0; x < stride; x++)
            {
                int left = x >= 4 ? picture.Pixels[row + x - 4] : 0;
                raw[target + 1 + x] = (byte)(picture.Pixels[row + x] - left);
            }
        }
        uint a = 1, b = 0;
        foreach (byte value in raw) { a = (a + value) % 65521; b = (b + a) % 65521; }
        MemoryStream zlib = new MemoryStream();
        zlib.WriteByte(0x78);
        zlib.WriteByte(0xDA);
        using (DeflateStream deflate = new DeflateStream(zlib, CompressionLevel.Optimal, true)) { deflate.Write(raw, 0, raw.Length); }
        uint adler = (b << 16) | a;
        zlib.Write(new byte[] { (byte)(adler >> 24), (byte)(adler >> 16), (byte)(adler >> 8), (byte)adler }, 0, 4);
        byte[] header = new byte[13];
        header[0] = (byte)(picture.Width >> 24); header[1] = (byte)(picture.Width >> 16); header[2] = (byte)(picture.Width >> 8); header[3] = (byte)picture.Width;
        header[4] = (byte)(picture.Height >> 24); header[5] = (byte)(picture.Height >> 16); header[6] = (byte)(picture.Height >> 8); header[7] = (byte)picture.Height;
        header[8] = 8; header[9] = 6; header[10] = 0; header[11] = 0; header[12] = 0;
        using (FileStream output = File.Create(path))
        {
            output.Write(new byte[] { 137, 80, 78, 71, 13, 10, 26, 10 }, 0, 8);
            Chunk(output, "IHDR", header);
            Chunk(output, "IDAT", zlib.ToArray());
            Chunk(output, "IEND", new byte[0]);
        }
    }

    static bool Overlaps(int x, int y, int w, int h, List<int[]> rects)
    {
        foreach (int[] r in rects)
        {
            if (x < r[0] + r[2] + Padding && r[0] < x + w + Padding && y < r[1] + r[3] + Padding && r[1] < y + h + Padding) { return true; }
        }
        return false;
    }

    static bool Transparent(Picture atlas, int x, int y, int w, int h)
    {
        for (int row = y; row < y + h; row++)
        {
            int at = (row * atlas.Width + x) * 4 + 3;
            for (int column = 0; column < w; column++) { if (atlas.Pixels[at + column * 4] != 0) { return false; } }
        }
        return true;
    }

    static int[] Place(ref Picture atlas, List<int[]> rects, int w, int h)
    {
        List<int[]> candidates = new List<int[]>();
        candidates.Add(new int[] { 0, 0 });
        foreach (int[] r in rects)
        {
            candidates.Add(new int[] { r[0] + r[2] + Padding, r[1] });
            candidates.Add(new int[] { r[0], r[1] + r[3] + Padding });
        }
        foreach (int[] point in candidates.Distinct(new PointComparer()).OrderBy(delegate(int[] p) { return p[1]; }).ThenBy(delegate(int[] p) { return p[0]; }))
        {
            if (point[0] + w > atlas.Width || point[1] + h > atlas.Height) { continue; }
            if (!Overlaps(point[0], point[1], w, h, rects) && Transparent(atlas, point[0], point[1], w, h)) { return new int[] { point[0], point[1], w, h }; }
        }
        int top = atlas.Height + Padding;
        Picture grown = new Picture();
        grown.Width = atlas.Width;
        grown.Height = top + h;
        grown.Pixels = new byte[grown.Width * grown.Height * 4];
        Array.Copy(atlas.Pixels, grown.Pixels, atlas.Pixels.Length);
        atlas = grown;
        return new int[] { 0, top, w, h };
    }

    class PointComparer : IEqualityComparer<int[]>
    {
        public bool Equals(int[] a, int[] b) { return a[0] == b[0] && a[1] == b[1]; }
        public int GetHashCode(int[] p) { return p[0] * 65599 + p[1]; }
    }

    public static string MergeAtlas(string[] pngs, string[] xmls, string outPng)
    {
        List<List<Match>> entries = xmls.Select(delegate(string xml) { return Entry.Matches(xml).Cast<Match>().ToList(); }).ToList();
        int best = 0;
        for (int i = 0; i < entries.Count; i++) { if (entries[i].Count >= entries[best].Count) { best = i; } }
        string text = xmls[best];
        string newline = text.Contains("\r\n") ? "\r\n" : "\n";
        HashSet<string> names = new HashSet<string>();
        List<int[]> rects = new List<int[]>();
        foreach (Match match in entries[best])
        {
            names.Add(match.Groups[1].Value);
            rects.Add(new int[] { int.Parse(match.Groups[2].Value), int.Parse(match.Groups[3].Value), int.Parse(match.Groups[4].Value), int.Parse(match.Groups[5].Value) });
        }
        Picture atlas = null;
        StringBuilder added = new StringBuilder();
        for (int i = 0; i < entries.Count; i++)
        {
            if (i == best) { continue; }
            Picture source = null;
            foreach (Match match in entries[i])
            {
                string name = match.Groups[1].Value;
                if (names.Contains(name)) { continue; }
                if (atlas == null) { atlas = ReadPng(pngs[best]); }
                if (source == null) { source = ReadPng(pngs[i]); }
                int sx = int.Parse(match.Groups[2].Value), sy = int.Parse(match.Groups[3].Value);
                int w = int.Parse(match.Groups[4].Value), h = int.Parse(match.Groups[5].Value);
                int[] rect = Place(ref atlas, rects, w, h);
                for (int row = 0; row < h; row++)
                {
                    Array.Copy(source.Pixels, ((sy + row) * source.Width + sx) * 4, atlas.Pixels, ((rect[1] + row) * atlas.Width + rect[0]) * 4, w * 4);
                }
                rects.Add(rect);
                names.Add(name);
                added.Append("\t<SubTexture>").Append(newline)
                     .Append("\t\t<name> ").Append(name).Append(" </name>").Append(newline)
                     .Append("\t\t<x> ").Append(rect[0]).Append(" </x>").Append(newline)
                     .Append("\t\t<y> ").Append(rect[1]).Append(" </y>").Append(newline)
                     .Append("\t\t<width> ").Append(rect[2]).Append(" </width>").Append(newline)
                     .Append("\t\t<height> ").Append(rect[3]).Append(" </height>").Append(newline)
                     .Append("\t</SubTexture>").Append(newline);
            }
        }
        if (atlas == null)
        {
            File.Copy(pngs[best], outPng, true);
            return text;
        }
        WritePng(outPng, atlas);
        int closing = text.LastIndexOf("</root>", StringComparison.Ordinal);
        return text.Substring(0, closing) + added.ToString() + text.Substring(closing);
    }
}
'@
if (-not ('PortedMerge' -as [type])) {
    Add-Type -TypeDefinition $MergeCode -Language CSharp -ReferencedAssemblies 'System.Core'
}

$SourceHashes = @{}

function Get-Sha([string]$Path) { (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash }

function Get-SourceSha([string]$Path) {
    if (-not $SourceHashes.ContainsKey($Path)) { $SourceHashes[$Path] = Get-Sha $Path }
    return $SourceHashes[$Path]
}

function Read-Table([string]$Path) {
    $table = @{}
    if (Test-Path -LiteralPath $Path) {
        foreach ($line in [IO.File]::ReadAllLines($Path, $Utf8)) {
            $parts = $line -split "`t", 2
            if ($parts.Count -eq 2) { $table[$parts[1]] = $parts[0] }
        }
    }
    return $table
}

function Write-Table([string]$Path, [hashtable]$Table) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Path) | Out-Null
    $lines = foreach ($key in ($Table.Keys | Sort-Object)) { "$($Table[$key])`t$key" }
    [IO.File]::WriteAllLines($Path, [string[]]@($lines), $Utf8)
}

function Read-Mods {
    $mods = @()
    if (Test-Path -LiteralPath $ModsPath) {
        foreach ($line in [IO.File]::ReadAllLines($ModsPath, $Utf8)) {
            $parts = $line -split "`t"
            if ($parts.Count -ge 3) {
                $needs = if ($parts.Count -ge 4) { @($parts[3] -split ',' | Where-Object { $_ }) } else { @() }
                $mods += [pscustomobject]@{ Order = [int]$parts[0]; Id = $parts[1]; Root = $parts[2]; Requires = $needs }
            }
        }
    }
    return @(Sort-Mods $mods)
}

function Sort-Mods($Mods) {
    $depth = @{}
    foreach ($mod in $Mods) { $depth[$mod.Id] = 0 }
    foreach ($round in 1..([Math]::Max(1, @($Mods).Count))) {
        foreach ($mod in $Mods) {
            foreach ($id in @($mod.Requires)) {
                if ($id -and $id -ne $mod.Id -and $depth.ContainsKey($id) -and $depth[$id] + 1 -gt $depth[$mod.Id]) { $depth[$mod.Id] = $depth[$id] + 1 }
            }
        }
    }
    return @($Mods | Sort-Object @{ Expression = { $depth[$_.Id] } }, Order)
}

function Read-Requires([string]$Folder) {
    $file = Join-Path $Folder 'requires.txt'
    if (-not (Test-Path -LiteralPath $file)) { return @() }
    return @([IO.File]::ReadAllLines($file, $Utf8) | ForEach-Object { $_.Trim().TrimStart([char]0xFEFF) } | Where-Object { $_ })
}

function Write-Mods($Mods) {
    New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
    $lines = foreach ($mod in ($Mods | Sort-Object Order)) {
        $line = "$($mod.Order)`t$($mod.Id)`t$($mod.Root)"
        if (@($mod.Requires | Where-Object { $_ }).Count) { $line += "`t" + (@($mod.Requires) -join ',') }
        $line
    }
    [IO.File]::WriteAllLines($ModsPath, [string[]]@($lines), $Utf8)
}

function Get-Kind([string]$Rel) {
    $r = $Rel.ToLowerInvariant()
    if ($r -match '^scripts\\item_defs\\vehicles\\[^\\]+\\list\.xml$') { return 'list' }
    if ($r -match '^scripts\\item_defs\\vehicles\\[^\\]+\\components\\[^\\]+\.xml$') { return 'components' }
    if ($r -match '^gui\\flash\\techtree\\tree-shared\.xml$') { return 'shared' }
    if ($r -match '^gui\\flash\\techtree\\[^\\]+-tree\.xml$') { return 'tree' }
    if ($r -match '^text\\lc_messages\\[^\\]+\.mo$') { return 'mo' }
    if ($r -match '^gui\\flash\\atlases\\[^\\]+\.(png|xml)$') { return 'atlas' }
    return $null
}

function Get-Partner([string]$Rel) {
    if ($Rel -match '\.png$') { return ($Rel -replace '\.png$', '.xml') }
    return ($Rel -replace '\.xml$', '.png')
}

function Remove-Empty([string]$Folder, [string]$Stop) {
    while ($Folder.Length -gt $Stop.Length -and (Test-Path -LiteralPath $Folder) -and -not (Get-ChildItem -LiteralPath $Folder -Force)) {
        Remove-Item -LiteralPath $Folder -Confirm:$false
        $Folder = Split-Path -Parent $Folder
    }
}

function Copy-File([string]$From, [string]$To) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $To) | Out-Null
    Copy-Item -LiteralPath $From -Destination $To -Force
}

function Get-Source($Mod, [string]$Rel, [string]$Hash) {
    foreach ($candidate in @((Join-Path (Join-Path $PartsDir $Mod.Id) $Rel), (Join-Path $Mod.Root "payload\res_mods\$Version\$Rel"))) {
        if ((Test-Path -LiteralPath $candidate) -and (Get-SourceSha $candidate) -eq $Hash) { return $candidate }
    }
    return $null
}

function Adopt-Legacy {
    $legacyRoot = Join-Path $GameDir '_tank_ports'
    $legacyState = Join-Path $legacyRoot 'install_state.txt'
    if (-not (Test-Path -LiteralPath $legacyState)) { return }
    $mods = @(Read-Mods)
    if ($mods | Where-Object { $_.Id -eq 'tank_ports' }) { return }
    $files = Read-Table $legacyState
    $written = Read-Table $WrittenPath
    foreach ($rel in $files.Keys) {
        $written[$rel] = $files[$rel]
        $target = Join-Path $Root $rel
        if ((Get-Kind $rel) -and (Test-Path -LiteralPath $target) -and (Get-Sha $target) -eq $files[$rel]) {
            Copy-File $target (Join-Path (Join-Path $PartsDir 'tank_ports') $rel)
        }
    }
    $legacyBackup = Join-Path $legacyRoot 'overwritten'
    if (Test-Path -LiteralPath $legacyBackup) {
        $base = (Resolve-Path -LiteralPath $legacyBackup).Path
        foreach ($file in Get-ChildItem -LiteralPath $legacyBackup -Recurse -File) {
            $rel = $file.FullName.Substring($base.Length + 1)
            $keep = Join-Path $StockDir $rel
            if (-not (Test-Path -LiteralPath $keep)) { Copy-File $file.FullName $keep }
        }
    }
    $order = 1 + (@($mods | ForEach-Object { $_.Order }) + 0 | Measure-Object -Maximum).Maximum
    $mods += [pscustomobject]@{ Order = $order; Id = 'tank_ports'; Root = $legacyRoot; Requires = @() }
    Write-Table (Join-Path $FilesDir 'tank_ports.txt') $files
    Write-Table $WrittenPath $written
    Write-Mods $mods
    Remove-Item -LiteralPath $legacyState -Confirm:$false
    if (Test-Path -LiteralPath $legacyBackup) { Remove-Item -LiteralPath $legacyBackup -Recurse -Force -Confirm:$false }
    "Took over the earlier _tank_ports install ($($files.Count) files) into $StateDir."
}

$Report = @{ copied = 0; merged = 0; removed = 0; restored = 0; kept = 0; same = 0 }

function Merge-Texts([string]$Kind, [string]$Rel, [string[]]$Sources) {
    $texts = [string[]]@($Sources | ForEach-Object { [IO.File]::ReadAllText($_, $Utf8) })
    switch ($Kind) {
        'list' { return [PortedMerge]::MergeList($texts, $Rel) }
        'components' { return [PortedMerge]::MergeComponents($texts, $Rel) }
        'shared' { return [PortedMerge]::MergeShared($texts) }
        'tree' { return [PortedMerge]::MergeTree($texts) }
    }
}

function Set-Path([string]$Rel, $Mods, [hashtable]$FilesByMod, [hashtable]$Written) {
    $target = Join-Path $Root $Rel
    $contributors = @($Mods | Where-Object { $FilesByMod[$_.Id].ContainsKey($Rel) })
    if ($contributors.Count -eq 0) {
        $keep = Join-Path $StockDir $Rel
        if (Test-Path -LiteralPath $keep) {
            Copy-File $keep $target
            Remove-Item -LiteralPath $keep -Confirm:$false
            Remove-Empty (Split-Path -Parent $keep) $StockDir
            $Report.restored++
        } elseif (Test-Path -LiteralPath $target) {
            Remove-Item -LiteralPath $target -Confirm:$false
            Remove-Empty (Split-Path -Parent $target) $Root
            $Report.removed++
        }
        $Written.Remove($Rel)
        return
    }
    $hashes = @($contributors | ForEach-Object { $FilesByMod[$_.Id][$Rel] } | Select-Object -Unique)
    $current = if (Test-Path -LiteralPath $target) { Get-Sha $target } else { $null }
    $kind = Get-Kind $Rel
    if ($hashes.Count -eq 1 -or -not $kind -or $kind -eq 'atlas') {
        if ($kind -eq 'atlas' -and $hashes.Count -gt 1) { return }
        $last = $contributors[-1]
        $hash = $FilesByMod[$last.Id][$Rel]
        if ($current -eq $hash) { $Written[$Rel] = $hash; $Report.same++; return }
        $source = $null
        $latestFirst = @($contributors)
        [array]::Reverse($latestFirst)
        foreach ($mod in $latestFirst) {
            if ($FilesByMod[$mod.Id][$Rel] -eq $hash) { $source = Get-Source $mod $Rel $hash }
            if ($source) { break }
        }
        if (-not $source) {
            foreach ($mod in $latestFirst) {
                $source = Get-Source $mod $Rel $FilesByMod[$mod.Id][$Rel]
                if ($source) { $hash = $FilesByMod[$mod.Id][$Rel]; break }
            }
        }
        if (-not $source) { Write-Warning "No copy of $Rel is left in any mod folder; it stays as it is."; return }
        Copy-File $source $target
        $Written[$Rel] = $hash
        $Report.copied++
        return
    }
    $sources = @()
    foreach ($mod in $contributors) {
        $source = Get-Source $mod $Rel $FilesByMod[$mod.Id][$Rel]
        if ($source) { $sources += $source } else { Write-Warning "$($mod.Id) has no copy of $Rel left; merged without it." }
    }
    if ($sources.Count -eq 0) { return }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
    if ($kind -eq 'mo') {
        [IO.File]::WriteAllBytes($target, [PortedMerge]::MergeMo([byte[][]]@($sources | ForEach-Object { , [IO.File]::ReadAllBytes($_) })))
    } else {
        [IO.File]::WriteAllText($target, (Merge-Texts $kind $Rel ([string[]]$sources)), $Utf8)
    }
    $Written[$Rel] = Get-Sha $target
    $Report.merged++
}

function Set-Atlas([string]$PngRel, $Mods, [hashtable]$FilesByMod, [hashtable]$Written) {
    $xmlRel = Get-Partner $PngRel
    $contributors = @($Mods | Where-Object { $FilesByMod[$_.Id].ContainsKey($PngRel) -and $FilesByMod[$_.Id].ContainsKey($xmlRel) })
    $pairs = @($contributors | ForEach-Object { "$($FilesByMod[$_.Id][$PngRel])/$($FilesByMod[$_.Id][$xmlRel])" } | Select-Object -Unique)
    if ($pairs.Count -le 1) {
        Set-Path $PngRel $Mods $FilesByMod $Written
        Set-Path $xmlRel $Mods $FilesByMod $Written
        return
    }
    $pngs = @()
    $xmls = @()
    foreach ($mod in $contributors) {
        $png = Get-Source $mod $PngRel $FilesByMod[$mod.Id][$PngRel]
        $xml = Get-Source $mod $xmlRel $FilesByMod[$mod.Id][$xmlRel]
        if ($png -and $xml) { $pngs += $png; $xmls += [IO.File]::ReadAllText($xml, $Utf8) }
        else { Write-Warning "$($mod.Id) has no copy of $PngRel left; merged without it." }
    }
    $pngTarget = Join-Path $Root $PngRel
    $xmlTarget = Join-Path $Root $xmlRel
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $pngTarget) | Out-Null
    $scratch = $pngTarget + '.merging'
    $text = [PortedMerge]::MergeAtlas([string[]]$pngs, [string[]]$xmls, $scratch)
    Move-Item -LiteralPath $scratch -Destination $pngTarget -Force
    [IO.File]::WriteAllText($xmlTarget, $text, $Utf8)
    $Written[$PngRel] = Get-Sha $pngTarget
    $Written[$xmlRel] = Get-Sha $xmlTarget
    $Report.merged += 2
}

function Update-Paths($Paths, $Mods) {
    $filesByMod = @{}
    foreach ($mod in $Mods) { $filesByMod[$mod.Id] = Read-Table (Join-Path $FilesDir "$($mod.Id).txt") }
    $written = Read-Table $WrittenPath
    $done = @{}
    foreach ($rel in ($Paths | Sort-Object -Unique)) {
        if ($done.ContainsKey($rel)) { continue }
        if ((Get-Kind $rel) -eq 'atlas') {
            $png = if ($rel -match '\.png$') { $rel } else { Get-Partner $rel }
            Set-Atlas $png $Mods $filesByMod $written
            $done[$png] = $true
            $done[(Get-Partner $png)] = $true
            continue
        }
        Set-Path $rel $Mods $filesByMod $written
        $done[$rel] = $true
    }
    Write-Table $WrittenPath $written
}

$ServerTail = '0.9.22\src\res\scripts\client\gui\mods\offline_lan_0922'
function New-Hook([string]$Call, [string]$Problem) {
    (@(
        'try:',
        '    from gui.mods.offline_lan_0922 import ported_bot_plans as _ported_bot_plans',
        "    _ported_bot_plans.$Call",
        'except Exception as _ported_error:',
        "    print('[Ported Tanks] ${Problem}: %s' % _ported_error)"
    ) -join "`r`n") + "`r`n"
}
$Hooks = @(
    [pscustomobject]@{ File = 'bot_fitting_data.py'; What = 'bot rows'; Text = (New-Hook 'merge(PLANS, CLASSES)' 'bot rows not loaded') },
    [pscustomobject]@{ File = 'credit_coefficients.py'; What = 'battle tiers'; Text = (New-Hook 'tiers(VEHICLE_TIERS)' 'battle tiers not loaded') }
)

function Find-Servers {
    $roots = @(Join-Path $GameDir '_internal\servers')
    foreach ($sub in @(Get-ChildItem -LiteralPath $GameDir -Directory -ErrorAction SilentlyContinue)) {
        $roots += Join-Path $sub.FullName '_internal\servers'
    }
    $sessions = Join-Path $env:LOCALAPPDATA 'WoTOfflineBattles\session-logs'
    foreach ($session in @(Get-ChildItem -LiteralPath $sessions -Directory -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 50)) {
        $log = Join-Path $session.FullName 'server.log'
        if (-not (Test-Path -LiteralPath $log)) { continue }
        foreach ($line in @(Get-Content -LiteralPath $log -TotalCount 5 -ErrorAction SilentlyContinue)) {
            if ($line -match '^Starting the 0\.9\.22 LAN server from (.+?)\s*$') { $roots += $Matches[1] }
        }
    }
    $found = [ordered]@{}
    foreach ($root in $roots) {
        $dir = Join-Path $root $ServerTail
        if (-not (Test-Path -LiteralPath (Join-Path $dir 'bot_fitting_data.py'))) { continue }
        $full = (Resolve-Path -LiteralPath $dir).Path
        $found[$full.ToLowerInvariant()] = $full
    }
    return @($found.Values)
}

function Add-Hook {
    $servers = @(Find-Servers)
    if (-not $servers.Count) {
        Write-Warning 'The LAN server of the offline launcher was not found, so ported tanks cannot join a battle and bots cannot drive them: battles run with stock tanks only. Start the offline launcher once, close it, and run this installer again.'
        return 'The LAN server of the offline launcher was not found.'
    }
    foreach ($dir in $servers) {
        Copy-Item -LiteralPath (Join-Path $ModRoot 'server\ported_bot_plans.py') -Destination (Join-Path $dir 'ported_bot_plans.py') -Force
        $fresh = @()
        foreach ($hook in $Hooks) {
            $table = Join-Path $dir $hook.File
            if (-not (Test-Path -LiteralPath $table)) {
                Write-Warning "The LAN server in $dir has no $($hook.File), so the $($hook.What) of ported tanks are not loaded."
                continue
            }
            $text = $Latin1.GetString([IO.File]::ReadAllBytes($table))
            if ($text.Contains('ported_bot_plans')) { continue }
            $lead = if ($text.EndsWith("`n")) { '' } else { "`r`n" }
            $added = $Latin1.GetBytes($lead + $hook.Text)
            $stream = [IO.File]::Open($table, [IO.FileMode]::Append)
            try { $stream.Write($added, 0, $added.Length) } finally { $stream.Close() }
            $fresh += $hook.What
        }
        if ($fresh.Count) {
            "The LAN server in $dir now loads the $($fresh -join ' and ') of ported tanks, so they can join battles and bots can drive them."
        } else {
            "The LAN server in $dir already loads the bot rows and battle tiers of ported tanks."
        }
    }
}

function Remove-Hook {
    foreach ($dir in @(Find-Servers)) {
        foreach ($hook in $Hooks) {
            $table = Join-Path $dir $hook.File
            if (-not (Test-Path -LiteralPath $table)) { continue }
            $text = $Latin1.GetString([IO.File]::ReadAllBytes($table))
            $at = $text.IndexOf($hook.Text, [StringComparison]::Ordinal)
            if ($at -ge 0) {
                [IO.File]::WriteAllBytes($table, $Latin1.GetBytes($text.Remove($at, $hook.Text.Length)))
                "The LAN server in $dir no longer loads the $($hook.What) of ported tanks."
            } elseif ($text.Contains('ported_bot_plans')) {
                "Take the ported_bot_plans lines out of the end of $table by hand."
            }
        }
        foreach ($leftover in @((Join-Path $dir 'ported_bot_plans.py')) + @(Get-ChildItem -LiteralPath (Join-Path $dir '__pycache__') -Filter 'ported_bot_plans.*' -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })) {
            if (Test-Path -LiteralPath $leftover) { Remove-Item -LiteralPath $leftover -Confirm:$false }
        }
    }
}

function Sync-Extensions {
    $wanted = @{}
    foreach ($mod in @(Read-Mods)) {
        foreach ($file in @(Get-ChildItem -LiteralPath (Join-Path $mod.Root 'server') -Filter 'ported_ext_*.py' -File -ErrorAction SilentlyContinue)) {
            $wanted[$file.Name] = $file.FullName
        }
    }
    foreach ($dir in @(Find-Servers)) {
        $stale = @(Get-ChildItem -LiteralPath $dir -Filter 'ported_ext_*.py' -File -ErrorAction SilentlyContinue | Where-Object { -not $wanted.ContainsKey($_.Name) })
        foreach ($old in $stale) {
            $cached = @(Get-ChildItem -LiteralPath (Join-Path $dir '__pycache__') -Filter "$($old.BaseName).*" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
            foreach ($leftover in @($old.FullName) + $cached) { Remove-Item -LiteralPath $leftover -Confirm:$false }
            "The LAN server in $dir no longer loads $($old.Name)."
        }
        foreach ($name in @($wanted.Keys | Sort-Object)) {
            Copy-Item -LiteralPath $wanted[$name] -Destination (Join-Path $dir $name) -Force
            "The LAN server in $dir loads the server extension $name."
        }
    }
}

New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
Adopt-Legacy
$mods = @(Read-Mods)
$mine = $mods | Where-Object { $_.Id -eq $ModId }
$oldFiles = if ($mine) { Read-Table (Join-Path $FilesDir "$ModId.txt") } else { @{} }

if ($Action -eq 'install') {
    $whole = 'allinone_tank_ports'
    $apart = @($mods | Where-Object { $_.Id -ne $ModId } | ForEach-Object { $_.Id })
    if ($ModId -eq $whole -and $apart.Count) {
        throw "The All-in-One pack already holds every ported pack. Remove $($apart -join ', ') first (each with its remove_*.ps1; the engine says which goes first), then run this installer again."
    }
    if ($ModId -ne $whole -and $apart -contains $whole) {
        throw "The All-in-One pack is installed and already holds $ModId. To install the packs one by one, run _AllinOne_Tank_ports\remove_$whole.ps1 first."
    }
    $requires = @(Read-Requires $ModRoot)
    $missing = @($requires | Where-Object { $_ -ne $ModId -and -not ($mods | Where-Object -Property Id -EQ $_) })
    if ($missing.Count) {
        $steps = ($missing | ForEach-Object { "_$_\install_$_.ps1" }) -join ', then '
        throw "$ModId needs $($missing -join ' and ') installed first. Run $steps, then run this installer again."
    }
    $payload = Join-Path $ModRoot "payload\res_mods\$Version"
    $newFiles = @{}
    foreach ($line in [IO.File]::ReadAllLines((Join-Path $ModRoot 'installed_files.txt'), $Utf8)) {
        if (-not $line.Trim()) { continue }
        $rel = $line.Trim() -replace '/', '\'
        $newFiles[$rel] = Get-SourceSha (Join-Path $payload $rel)
    }
    $others = @($mods | Where-Object { $_.Id -ne $ModId })
    $otherFiles = @{}
    foreach ($mod in $others) { $otherFiles[$mod.Id] = Read-Table (Join-Path $FilesDir "$($mod.Id).txt") }
    $myParts = Join-Path $PartsDir $ModId
    if (Test-Path -LiteralPath $myParts) { Remove-Item -LiteralPath $myParts -Recurse -Force -Confirm:$false }
    foreach ($rel in $newFiles.Keys) {
        $target = Join-Path $Root $rel
        $claimed = @($others | Where-Object { $otherFiles[$_.Id].ContainsKey($rel) })
        if ((Test-Path -LiteralPath $target) -and $claimed.Count -eq 0 -and -not $oldFiles.ContainsKey($rel)) {
            $keep = Join-Path $StockDir $rel
            if (-not (Test-Path -LiteralPath $keep) -and (Get-Sha $target) -ne $newFiles[$rel]) {
                Copy-File $target $keep
                $Report.kept++
            }
        }
        $conflict = @($claimed | Where-Object { $otherFiles[$_.Id][$rel] -ne $newFiles[$rel] })
        if ((Get-Kind $rel) -or $conflict.Count) {
            Copy-File (Join-Path $payload $rel) (Join-Path $myParts $rel)
            $SourceHashes[(Join-Path $myParts $rel)] = $newFiles[$rel]
        }
        foreach ($mod in $conflict) {
            $theirs = Join-Path (Join-Path $PartsDir $mod.Id) $rel
            if (Test-Path -LiteralPath $theirs) { continue }
            $source = Get-Source $mod $rel $otherFiles[$mod.Id][$rel]
            if (-not $source -and (Test-Path -LiteralPath $target) -and (Get-Sha $target) -eq $otherFiles[$mod.Id][$rel]) { $source = $target }
            if ($source) { Copy-File $source $theirs }
        }
    }
    Write-Table (Join-Path $FilesDir "$ModId.txt") $newFiles
    $order = 1 + (@($mods | ForEach-Object { $_.Order }) + 0 | Measure-Object -Maximum).Maximum
    $mods = @(Sort-Mods (@($others) + @([pscustomobject]@{ Order = $order; Id = $ModId; Root = $ModRoot; Requires = $requires })))
    Write-Mods $mods
    $paths = @($oldFiles.Keys) + @($newFiles.Keys)
    Update-Paths $paths $mods
    $serverNote = Add-Hook
    Sync-Extensions
    "Installed $($newFiles.Count) files of $ModId into $Root ($($Report.copied) copied, $($Report.same) already in place, $($Report.merged) merged with other ported mods, $($Report.removed) left over from an earlier version removed)."
    $serverNote
    if ($Report.kept) { "Kept $($Report.kept) files of another mod in $StockDir; they come back when every ported mod is removed." }
    if ($others.Count) { "Also installed: $(($others | ForEach-Object { $_.Id }) -join ', '). Files both mods bring are shared or merged, so each stays complete." }
    $offline = Get-ChildItem -LiteralPath (Join-Path $GameDir "mods\$Version") -Filter 'org.colorfulmeans.offline_lan_0922_*.wotmod' -ErrorAction SilentlyContinue
    if (-not $offline) { 'The offline LAN mod was not found: the tanks load, but shop prices and style grants need that mod.' }
} else {
    $needers = @($mods | Where-Object { $_.Id -ne $ModId -and @($_.Requires) -contains $ModId })
    if ($mine -and $needers.Count) {
        $steps = ($needers | ForEach-Object { "_$($_.Id)\remove_$($_.Id).ps1" }) -join ', then '
        throw "$ModId is needed by $(($needers | ForEach-Object { $_.Id }) -join ' and '). Run $steps first, then run this again."
    }
    if (-not $mine) {
        "$ModId is not installed."
    } else {
        $mods = @(Sort-Mods @($mods | Where-Object { $_.Id -ne $ModId }))
        Write-Mods $mods
        Remove-Item -LiteralPath (Join-Path $FilesDir "$ModId.txt") -Confirm:$false
        Update-Paths @($oldFiles.Keys) $mods
        $myParts = Join-Path $PartsDir $ModId
        if (Test-Path -LiteralPath $myParts) { Remove-Item -LiteralPath $myParts -Recurse -Force -Confirm:$false }
        "Removed $ModId from $Root ($($Report.removed) files deleted, $($Report.restored) files of another mod put back, $($Report.copied + $Report.merged) files rebuilt for the ported mods still installed)."
        Sync-Extensions
        if ($mods.Count -eq 0) {
            $serverNote = Remove-Hook
            if ($serverNote) { $serverNote }
        } else {
            "Still installed: $(($mods | ForEach-Object { $_.Id }) -join ', ')."
        }
    }
}
foreach ($warning in [PortedMerge]::Warnings) { Write-Warning $warning }
[PortedMerge]::Warnings.Clear()
if (@(Read-Mods).Count -eq 0) {
    foreach ($folder in @($PartsDir, $FilesDir)) {
        if (Test-Path -LiteralPath $folder) { Remove-Item -LiteralPath $folder -Recurse -Force -Confirm:$false }
    }
    if (Test-Path -LiteralPath $WrittenPath) { Remove-Item -LiteralPath $WrittenPath -Confirm:$false }
    if (Test-Path -LiteralPath $ModsPath) { Remove-Item -LiteralPath $ModsPath -Confirm:$false }
    Remove-Empty $StockDir $StateDir
    Remove-Empty $StateDir $GameDir
}
