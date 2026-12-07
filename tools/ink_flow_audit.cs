using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Text.Json;
using System.Text.RegularExpressions;
using Ink.Runtime;

sealed class Fixture
{
    readonly Story story;
    readonly string start;
    readonly List<string> trace = new();
    string scene;
    string error;
    public Fixture(string file)
    {
        string content = File.ReadAllText(file);
        story = new Story(content);
        using var doc = JsonDocument.Parse(content);
        var names = new HashSet<string>();
        FindExternal(doc.RootElement, names);
        foreach (var name in names)
            story.BindExternalFunctionGeneral(name, args => Invoke(name, args), true);
        story.onError += (message, type) =>
        {
            if (type.ToString() != "Error") return;
            error = message;
        };
        start = Regex.Replace(story.state.ToJson(), "\"storySeed\":-?\\d+", "\"storySeed\":87391");
    }

    static void FindExternal(JsonElement element, HashSet<string> names)
    {
        if (element.ValueKind == JsonValueKind.Array)
            foreach (var item in element.EnumerateArray()) FindExternal(item, names);
        if (element.ValueKind == JsonValueKind.Object)
            foreach (var pair in element.EnumerateObject())
                if (pair.Name == "x()") names.Add(pair.Value.GetString());
                else FindExternal(pair.Value, names);
    }

    object Invoke(string name, object[] args)
    {
        switch (name)
        {
            case "_Assert":
            case "_PushCodexHistoryExternal":
                return false;
            case "_GetActiveSceneId":
                return scene;
            case "_GetOutfitScoreExternal":
                trace.Add(name + " " + string.Join(" ", args));
                return 0;
            case "_CountCompletedSigils":
                return 0;
            case "_DescribeCensusFactExternal":
            case "_DescribeOutfitExternal":
            case "_DescribeOutfitItemExternal":
            case "_DescribeSigilExternal":
            case "_GetTokenAssignedToSlot":
                if (args.Length > 0) trace.Add(name + " " + string.Join(" ", args));
                return "";
            default:
                if (args.Length > 0 && name != "_UpdateCensusPagesExternal")
                    trace.Add(name + " " + string.Join(" ", args));
                return false;
        }
    }

    void Reset(string snapshot, string origin)
    {
        story.state.LoadJson(snapshot);
        trace.Clear();
        error = null;
        scene = origin;
    }

    public Step Enter(string knot, int day, string season = null)
    {
        Reset(start, day == 0 ? "Intro" : "AtticMenu");
        if (day > 0) story.variablesState["daysPassed"] = day;
        if (season != null)
        {
            var currentSeason = new InkList("seasons", story);
            currentSeason.AddItem(season);
            story.variablesState["currentSeason"] = currentSeason;
        }
        try
        {
            if (knot != null) story.ChoosePathString(knot);
            return Read();
        }
        catch (Exception failure)
        {
            return new Step(trace.ToArray(), Array.Empty<string>(), null, scene, "exception", failure.Message);
        }
    }

    public Step Choose(Step step, int choice)
    {
        Reset(step.Snapshot, step.Scene);
        try
        {
            story.ChooseChoiceIndex(choice);
            return Read();
        }
        catch (Exception failure)
        {
            return new Step(trace.ToArray(), Array.Empty<string>(), null, scene, "exception", failure.Message);
        }
    }

    Step Read()
    {
        int steps = 0;
        while (story.canContinue && steps++ < 120 && error == null)
        {
            foreach (var line in story.Continue().Split('\n'))
            {
                var s = line.Trim();
                if (s.StartsWith("@loadScene "))
                    scene = s.Split(' ', StringSplitOptions.RemoveEmptyEntries)[1];
                if (s.StartsWith("@") && !s.StartsWith("@log ", StringComparison.OrdinalIgnoreCase))
                    trace.Add(s);
                if (s.StartsWith(">>") && !s.StartsWith(">>>LOCKED")) trace.Add(s);
            }
        }
        var paths = story.currentChoices.Select(x => x.targetPath.ToString()).ToArray();
        return new Step(trace.ToArray(), paths, paths.Length > 0 ? story.state.ToJson() : null,
            scene, error != null ? "Ink error" : story.canContinue ? "budget" : "ok", error);
    }
}

record Step(string[] Trace, string[] Choices, string Snapshot, string Scene, string Status, string Error);

class Probe
{
    static void Main(string[] args)
    {
        var left = new Fixture(args[0]);
        var right = new Fixture(args[1]);
        var profile = args[3].Split(':', 2);
        int day = int.Parse(profile[0]);
        string season = profile.Length == 2 ? profile[1] : null;
        var knots = JsonSerializer.Deserialize<string[]>(File.ReadAllText(args[2]));
        var outcomes = new Dictionary<string,int>();
        using var diff = new StreamWriter(args[4], false);
        bool Compare(string label, Step a, Step b)
        {
            string kind = a.Status == "ok" && b.Status == "ok" ? "matched" : "stubbed_or_ended";
            if (a.Status != b.Status || !a.Trace.SequenceEqual(b.Trace) || !a.Choices.SequenceEqual(b.Choices))
            {
                kind = "differences";
                diff.WriteLine(JsonSerializer.Serialize(new { label,
                    originalStatus = a.Status, localizedStatus = b.Status, originalTrace = a.Trace,
                    localizedTrace = b.Trace, originalChoices = a.Choices, localizedChoices = b.Choices,
                    originalError = a.Error, localizedError = b.Error }));
            }
            outcomes[kind] = outcomes.GetValueOrDefault(kind) + 1;
            return kind == "matched" && a.Snapshot != null && b.Snapshot != null;
        }

        var early = new Queue<(string label, Step a, Step b, int depth)>();
        early.Enqueue(("story_entry", left.Enter(null, 0), right.Enter(null, 0), 0));
        int budget = 300;
        while (early.Count > 0 && budget-- > 0)
        {
            var (label,a,b,depth) = early.Dequeue();
            if (Compare(label,a,b) && depth < 5)
                for (int i=0; i<a.Choices.Length; i++)
                    early.Enqueue((label + "/" + i, left.Choose(a,i), right.Choose(b,i), depth+1));
        }
        foreach (var knot in knots)
        {
            var a = left.Enter(knot, day, season);
            var b = right.Enter(knot, day, season);
            if (Compare(knot,a,b) && a.Choices.Length <= 7)
                for (int i=0; i<a.Choices.Length; i++)
                    Compare(knot + "/" + i, left.Choose(a,i), right.Choose(b,i));
        }
        Console.WriteLine(JsonSerializer.Serialize(new {day, season, namedEntries = knots.Length, outcomes}));
    }
}
